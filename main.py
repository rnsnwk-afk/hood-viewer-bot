import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from html import escape
from pathlib import Path
from urllib.parse import unquote, parse_qsl, urlencode

from aiohttp import ClientError, ClientSession, ClientTimeout, web
from dotenv import load_dotenv

import economy
import viewer
from storage import lock_row, transaction

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
BOT = os.getenv("BOT_TOKEN", "")
CLIENT = os.getenv("KICK_CLIENT_ID", "")
SECRET = os.getenv("KICK_CLIENT_SECRET", "")
BASE = os.getenv("PUBLIC_URL", "").rstrip("/") or (
    "https://" + os.environ["VERCEL_PROJECT_PRODUCTION_URL"]
    if os.getenv("VERCEL_PROJECT_PRODUCTION_URL")
    else ""
)
DB = os.getenv("DATABASE_PATH", str(ROOT / "kick.sqlite3"))
CALLBACK = BASE + "/oauth/kick/callback"


def setup():
    with transaction(DB, write=True) as execute:
        execute("""CREATE TABLE IF NOT EXISTS links(
            tg BIGINT PRIMARY KEY, kick BIGINT UNIQUE NOT NULL, name TEXT NOT NULL)""")
        execute("""CREATE TABLE IF NOT EXISTS kick_redemptions(
            redemption_id TEXT PRIMARY KEY, reward_id TEXT NOT NULL, kick_id BIGINT NOT NULL,
            point_cost BIGINT NOT NULL, redeemed_at TEXT NOT NULL, telegram_id BIGINT)""")
        execute("""CREATE TABLE IF NOT EXISTS attempts(
            tg BIGINT PRIMARY KEY, state TEXT UNIQUE, verifier TEXT,
            expires BIGINT NOT NULL, receipt TEXT UNIQUE, kick BIGINT, name TEXT)""")

        economy.setup(execute)


_BOT_NAME = ["", 0.0]  # what getMe said, and when


def bot_username():
    """The bot's real @username: Telegram's answer when known, else BOT_USERNAME."""
    return _BOT_NAME[0] or os.getenv("BOT_USERNAME", "HoodhqApp").lstrip("@")


async def bot_name(http):
    """Ask Telegram who we are (hourly): a renamed bot must not break t.me links."""
    if not _BOT_NAME[0] or time.time() - _BOT_NAME[1] > 3600:
        try:
            name = (await telegram(http, "getMe"))["username"]
            if isinstance(name, str) and name:
                _BOT_NAME[:] = [name, time.time()]
        except Exception as ex:  # keep the last known name
            print("getMe:", type(ex).__name__, flush=True)
    return bot_username()


def init_data(request):
    """Signed Telegram init data. Clients whose data has non-Latin characters
    (Telegram Desktop) send it percent-encoded with an "enc:" prefix: browsers
    refuse such characters in headers."""
    raw = request.headers.get("X-Telegram-Init-Data", "")
    return unquote(raw[4:]) if raw.startswith("enc:") else raw


def identity(request):
    try:
        pairs = parse_qsl(
            init_data(request),
            strict_parsing=True,
            keep_blank_values=True,
        )
        data = dict(pairs)
        if not BOT or len(pairs) != len(data):
            raise ValueError()
        signature = data.pop("hash")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        key = hmac.digest(b"WebAppData", BOT.encode(), "sha256")
        expected = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if (
            not hmac.compare_digest(expected, signature)
            or not -30 <= time.time() - int(data["auth_date"]) <= 3600
        ):
            raise ValueError()
        uid = json.loads(data["user"])["id"]
        if type(uid) is not int or uid <= 0:
            raise ValueError()
        return uid
    except (KeyError, ValueError, TypeError):
        raise web.HTTPUnauthorized(text="Откройте приложение заново из Telegram.")


async def clientlog(request):
    """Front-end errors from clients we can't inspect (Telegram Desktop)."""
    try:
        body = json.dumps(await request.json(), ensure_ascii=False)[:2000]
    except (ValueError, web.HTTPException):
        body = "?"
    print("CLIENTLOG", request.headers.get("User-Agent", "")[:160], body, flush=True)
    return web.Response(status=204)


async def overlay(request):
    """Stream overlay poll: the next approved donation, by the secret in the overlay link."""
    import donate

    try:
        key = str((await request.json()).get("k", ""))
    except (ValueError, AttributeError, web.HTTPException):
        raise web.HTTPBadRequest()
    with transaction(DB, write=True) as q:
        found = donate.next_for_overlay(q, key)
    if found is None:
        raise web.HTTPForbidden(text="Неверная ссылка оверлея")
    return web.json_response(found)


async def status(request):
    uid = identity(request)
    with transaction(DB) as execute:
        row = execute("SELECT name FROM links WHERE tg=?", (uid,)).fetchone()
    return web.json_response({"name": row[0] if row else None})


async def start(request):
    uid = identity(request)
    if not all((CLIENT, SECRET, BASE, request.app["bot_name"])):
        raise web.HTTPServiceUnavailable(text="Подключение Kick ещё не настроено.")
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    with transaction(DB, write=True) as execute:
        execute("DELETE FROM attempts WHERE expires <= ?", (int(time.time()),))
        execute(
            "INSERT INTO attempts(tg,state,verifier,expires) VALUES(?,?,?,?) ON CONFLICT(tg) DO UPDATE SET state=excluded.state,verifier=excluded.verifier,expires=excluded.expires,receipt=NULL,kick=NULL,name=NULL",
            (uid, state, verifier, int(time.time()) + 600),
        )
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    query = urlencode(
        dict(
            client_id=CLIENT,
            response_type="code",
            redirect_uri=CALLBACK,
            scope="user:read",
            code_challenge_method="S256",
            code_challenge=challenge,
            state=state,
        )
    )
    return web.json_response({"url": "https://id.kick.com/oauth/authorize?" + query})


def result_page(title, detail, bot_name, receipt=None):
    link = f"https://t.me/{bot_name}" + ("?start=k_" + receipt if receipt else "")
    action = "Подтвердить в Telegram" if receipt else "Вернуться в бот"
    return web.Response(
        content_type="text/html",
        text=f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title><link rel="stylesheet" href="/style.css">
<main><div class="mark">K</div><h1>{escape(title)}</h1><p>{escape(detail)}</p><a class="button primary" href="{escape(link)}">{action}</a></main></html>""",
    )


async def callback(request):
    bot_name = request.app["bot_name"]
    state = request.query.get("state", "")
    with transaction(DB, write=True) as execute:
        row = execute(
            "SELECT verifier,tg FROM attempts WHERE state=? AND verifier IS NOT NULL AND expires>?"
            + lock_row(),
            (state, int(time.time())),
        ).fetchone()
        if row:
            execute("UPDATE attempts SET verifier=NULL WHERE state=?", (state,))
    if not row or not request.query.get("code") or request.query.get("error"):
        return result_page(
            "Подключение прервано", "Откройте Mini App и начните ещё раз.", bot_name
        )
    http = request.app["http"]
    try:
        async with http.post(
            "https://id.kick.com/oauth/token",
            data=dict(
                client_id=CLIENT,
                client_secret=SECRET,
                code=request.query["code"],
                code_verifier=row[0],
                redirect_uri=CALLBACK,
                grant_type="authorization_code",
            ),
        ) as r:
            r.raise_for_status()
            token = (await r.json())["access_token"]
        async with http.get(
            "https://api.kick.com/public/v1/users",
            headers={"Authorization": "Bearer " + token},
        ) as r:
            r.raise_for_status()
            profile = (await r.json())["data"][0]
        kick, name = int(profile["user_id"]), profile["name"]
        if not isinstance(name, str) or not name or kick <= 0:
            raise ValueError()
    except (ClientError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
        return result_page(
            "Kick не ответил",
            "Попробуйте подключиться ещё раз через Mini App.",
            bot_name,
        )
    receipt = secrets.token_urlsafe(24)
    with transaction(DB, write=True) as execute:
        updated = execute(
            "UPDATE attempts SET receipt=?,kick=?,name=? WHERE state=? AND expires>?",
            (receipt, kick, name, state, int(time.time())),
        ).rowcount
    if not updated:
        return result_page("Ссылка устарела", "Начните подключение ещё раз.", bot_name)
    return result_page(
        name,
        "Это ваш профиль Kick? Подтвердите его в том же Telegram-аккаунте, где начали подключение.",
        bot_name,
        receipt,
    )


def finish(uid, receipt):
    with transaction(DB, write=True) as execute:
        row = execute(
            "SELECT kick,name FROM attempts WHERE tg=? AND receipt=? AND expires>?"
            + lock_row(),
            (uid, receipt, int(time.time())),
        ).fetchone()
        if not row:
            return "Ссылка устарела или открыта в другом Telegram-аккаунте. Начните снова в Mini App."
        execute("DELETE FROM attempts WHERE tg=?", (uid,))
        try:
            execute(
                "INSERT INTO links VALUES(?,?,?) ON CONFLICT(tg) DO UPDATE SET kick=excluded.kick,name=excluded.name",
                (uid, *row),
            )
        except Exception as error:
            if (
                not isinstance(error, sqlite3.IntegrityError)
                and getattr(error, "sqlstate", None) != "23505"
            ):
                raise
            return "Этот профиль Kick уже подключён к другому Telegram-аккаунту."
        economy.linked(execute, uid, row[0])
        return f"Kick подключён · {row[1]}"


def file_base():
    return f"https://api.telegram.org/file/bot{BOT}/" + (
        "test/" if os.getenv("TELEGRAM_TEST") == "1" else ""
    )


async def telegram(http, method, **params):
    prefix = "test/" if os.getenv("TELEGRAM_TEST") == "1" else ""
    async with http.post(
        f"https://api.telegram.org/bot{BOT}/{prefix}{method}", json=params, timeout=45
    ) as r:
        data = await r.json()
        if not data.get("ok"):
            raise RuntimeError(
                f"Telegram {method}: HTTP {r.status} {str(data.get('description', ''))[:200]}"
            )
        return data["result"]


async def handle_update(http, update):
    import bot_actions

    if await bot_actions.handle(http, update):
        return
    msg = update.get("message", {})
    cmd = msg.get("text", "").split(maxsplit=1)
    if (
        msg.get("chat", {}).get("type") == "private"
        and cmd
        and cmd[0].split("@")[0] == "/start"
    ):
        uid = msg["chat"]["id"]
        inviter = (
            int(cmd[1][2:])
            if len(cmd) == 2
            and cmd[1].startswith("r_")
            and cmd[1][2:].isdigit()
            and len(cmd[1]) <= 18
            else None
        )
        with transaction(DB, write=True) as q:
            economy.member(q, uid, inviter)
            reason = economy.banned(q, uid)
            chat = q("SELECT MAX(chat) FROM channels WHERE enabled=1").fetchone()[0] or 0
        markup = {
            "inline_keyboard": [
                [{"text": "Открыть приложение", "web_app": {"url": BASE}}]
            ]
        }
        with transaction(DB) as q:
            stopped = economy.paused(q) if not economy.staff(uid) else ""
        if reason:
            text = "Аккаунт заблокирован: " + reason
        elif stopped:
            text = "⏸ Бот на технических работах. Скоро вернёмся — загляните чуть позже."
        elif len(cmd) == 2 and cmd[1].startswith("k_"):
            text = finish(uid, cmd[1][2:])
        else:
            # Buttons straight to the useful screens under the welcome picture.
            markup = [
                [{"text": "🪙 Открыть приложение", "web_app": {"url": BASE}}],
                [
                    {"text": "📈 Задания", "web_app": {"url": BASE + "/?screen=tasks"}},
                    {"text": "🎲 Ежедневный кейс", "web_app": {"url": BASE + "/?screen=daily"}},
                ],
                [{"text": "💸 Магазин", "web_app": {"url": BASE + "/?screen=shop"}}],
            ]
            await welcome(http, uid, chat, markup)
            return
        await telegram(http, "sendMessage", chat_id=uid, text=text, reply_markup=markup)


# Hood's animated pack (t.me/addemoji/hoodhqm); the coin is ours (hood_by_HoodhqApp),
# Kick from MellstroyEmoji. PREMIUM_EMOJI overrides any of them.
PREMIUM = {
    "🪙": "6080330955510260449",  # Монета Hood, анимированная
    "🟩": "5231454240236385178",  # Логотип Kick
    "📊": "5379693387190418402",  # Монета со стрелкой
    "📈": "5380016403090814439",  # График вверх
    "💼": "5382349833052920731",  # Hood
    "🃏": "5382041407156427772",  # Фишка H
    "💸": "5379818508177682376",  # Деньги H
    "🎲": "5379617976154632167",  # Кубик H
    "🎰": "5381919004883464143",  # Слот HHH
    "📱": "5381883103251835044",  # Телефон
}
# UP-X logo in two halves (t.me/addemoji/hoodtop).
UPX_EMOJI = ("5467756013648131661", "5469742775324949061")


def emoji(char, premium=True):
    """A premium emoji when its ID is known, else the plain one."""
    try:
        extra = json.loads(os.getenv("PREMIUM_EMOJI") or "{}")
    except ValueError:
        extra = {}
    ids = {**PREMIUM, **(extra if isinstance(extra, dict) else {})}
    eid = str(ids.get(char, "")) if premium and isinstance(ids, dict) else ""
    return f'<tg-emoji emoji-id="{escape(eid)}">{char}</tg-emoji>' if eid.isdigit() else char


def keyboard(rows, premium=True):
    """Inline keyboard; a leading emoji with a known premium ID becomes the button's animated icon."""
    out = []
    for row in rows:
        line = []
        for b in row:
            b = dict(b)
            char, _, rest = b["text"].partition(" ")
            tag = emoji(char, premium) if rest else ""
            eid = tag.split('"')[1] if tag.startswith("<tg-emoji") else ""
            if eid:
                b["text"], b["icon_custom_emoji_id"] = rest, eid
            line.append(b)
        out.append(line)
    return {"inline_keyboard": out}


def welcome_text(chat, premium=True):
    e = lambda c: emoji(c, premium)  # noqa: E731
    upx = (
        "".join(f'<tg-emoji emoji-id="{i}">✨</tg-emoji>' for i in UPX_EMOJI)
        if premium
        else "UP-X"
    )
    earn = (
        f"{e('📊')} <b>+{chat} {economy.coins_word(chat)}</b> за каждые 10 минут в чате эфира"
        if chat
        else f"{e('📊')} Монеты за сообщения в чате эфира"
    )
    lines = [
        f"{e('🪙')} <b>Магазин наград Hood</b>",
        f"Смотрите эфиры на {e('🟩')} Kick и меняйте монеты на призы.",
        "",
        earn,
        f"{e('📈')} Задания и {e('💼')} бонус за друзей",
        f"{e('🃏')} NFT · {e('💸')} USDT · {e('🎲')} кейсы · {e('🎰')} бонуски · Premium",
        f"{e('🎲')} <b>Бесплатный кейс каждый день</b>",
    ]
    if economy.flag("registration_tasks"):
        lines.append(f"{upx} Проекты: промокод <code>{economy.UPX['promo']}</code>")
    lines += ["", f"{e('📱')} Откройте приложение и подключите Kick."]
    return "\n".join(lines)


async def welcome(http, uid, chat, markup):
    photo = BASE + "/art/start-banner.jpg"
    # Premium emoji need the bot owner to have Telegram Premium; retry plain if Telegram refuses.
    for premium in (True, False):
        try:
            await telegram(
                http,
                "sendPhoto",
                chat_id=uid,
                photo=photo,
                caption=welcome_text(chat, premium),
                parse_mode="HTML",
                reply_markup=keyboard(markup, premium),
            )
            return
        except RuntimeError:
            if not premium:
                break
    # Photo unreachable (local run without PUBLIC_URL): text alone still works.
    await telegram(
        http,
        "sendMessage",
        chat_id=uid,
        text=welcome_text(chat, False),
        parse_mode="HTML",
        reply_markup=keyboard(markup, False),
    )


async def safe_update(http, update):
    """Handle one update without letting it block the ones behind it.

    Telegram redelivers an update until it is acknowledged, so a deterministic
    error (validation, a user who blocked the bot) would stall the whole queue.
    Only a payment is worth redelivering: crediting it is idempotent.
    """
    try:
        await handle_update(http, update)
    except asyncio.CancelledError:
        raise
    except Exception as ex:
        if (
            not isinstance(ex, web.HTTPException)
            and update.get("message", {}).get("successful_payment")
        ):
            raise
        print(
            "update", update.get("update_id"), type(ex).__name__,
            getattr(ex, "text", "") or ex, flush=True,
        )


async def poll(http):
    offset = 0
    while True:
        try:
            updates = await telegram(
                http,
                "getUpdates",
                offset=offset,
                timeout=25,
                allowed_updates=["message", "pre_checkout_query", "callback_query"],
            )
            for update in updates:
                await safe_update(http, update)
                offset = update["update_id"] + 1
        except asyncio.CancelledError:
            raise
        except Exception as ex:
            print("poll:", type(ex).__name__, flush=True)
            await asyncio.sleep(3)


async def lifecycle(app):
    setup()
    async with ClientSession(timeout=ClientTimeout(total=15)) as http:
        app["http"] = http
        task = None
        if BOT:
            if not BASE.startswith("https://") or not CLIENT or not SECRET:
                raise RuntimeError("Заполните PUBLIC_URL и ключи Kick в .env")
            app["bot_name"] = (await telegram(http, "getMe"))["username"]
            await telegram(
                http,
                "setChatMenuButton",
                menu_button={
                    "type": "web_app",
                    "text": "Открыть",
                    "web_app": {"url": BASE},
                },
            )
            task = asyncio.create_task(poll(http))
        try:
            yield
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


@web.middleware
async def privacy(request, handler):
    response = await handler(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return response


app = web.Application(middlewares=[privacy], client_max_size=2500000)
app["bot_name"] = ""
app.cleanup_ctx.append(lifecycle)
for url, filename in [
    ("/", "index.html"),
    ("/style.css", "style.css"),
    ("/app.js", "app.js"),
    ("/telegram-web-app.js", "telegram-web-app.js"),
    ("/overlay.html", "overlay.html"),
]:

    async def static(request, file=filename):
        return web.FileResponse(ROOT / "public" / file)

    app.router.add_get(url, static)


async def local_events(request):
    import kick_events

    data = await request.read()
    if not kick_events.verify(request.headers, data):
        raise web.HTTPUnauthorized()
    kind = request.headers.get("Kick-Event-Type")
    if kind in economy.EVENTS and request.headers.get("Kick-Event-Version") == "1":
        kick_events.record(
            DB, json.loads(data), kind, request.headers["Kick-Event-Message-Timestamp"]
        )
        if kind == kick_events.EVENT:
            headers = {
                k: v
                for k, v in request.headers.items()
                if k.lower().startswith("kick-event-")
            }
            kick_events.capture(DB, headers, data)
    return web.Response(status=204)


if (ROOT / "public" / "art").is_dir():
    app.router.add_static("/art", ROOT / "public" / "art")
app.router.add_post("/api/kick/events", local_events)
app.router.add_post("/api/app", viewer.endpoint)
app.router.add_post("/api/partner", viewer.partner)
app.router.add_post("/api/status", status)
app.router.add_post("/api/clientlog", clientlog)
app.router.add_post("/api/overlay", overlay)
app.router.add_post("/api/kick/connect", start)
app.router.add_get("/oauth/kick/callback", callback)

if __name__ == "__main__":
    web.run_app(
        app,
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8080")),
        access_log=None,
    )
