"""Giveaways: Hood creates one in the app, the bot posts it to a channel with a
"join" button, and when time runs out the worker draws winners among subscribers."""

import html
import re
import secrets
from datetime import datetime

import economy as e
import main
from storage import transaction

MEMBER = ("member", "administrator", "creator")


def create(q, uid, d):
    e.authorize(e.role(uid) == "hood")
    channel = str(d.get("channel", "")).strip() or "@hoodhqm"
    e.require(re.fullmatch(r"@[A-Za-z0-9_]{4,32}|-\d{5,20}", channel), "Укажите @канал, @группу или ID чата")
    minutes = d.get("minutes")
    if minutes is None and type(d.get("hours")) is int:
        minutes = d["hours"] * 60
    e.require(type(minutes) is int and 1 <= minutes <= 60 * 24 * 30, "Длительность: от 1 минуты до 30 дней")
    winners = d.get("winners")
    e.require(type(winners) is int and 1 <= winners <= 100, "Победителей: от 1 до 100")
    coins = d.get("coins") or 0
    e.require(type(coins) is int and 0 <= coins <= 10**7, "Проверьте монеты")
    prize = str(d.get("prize", "")).strip()
    e.require(prize or coins, "Укажите приз или монеты")
    e.require(len(prize) <= 200, "Приз: до 200 знаков")
    gid = e.token()
    q(
        """INSERT INTO giveaways(id,title,prize,coins,winners,ends,channel,status,need_kick,created,creator)
           VALUES(?,?,?,?,?,?,?,'new',?,?,?)""",
        (gid, e.text(d.get("title", ""), 100), prize, coins, winners,
         e.now() + minutes * 60, channel, int(bool(d.get("need_kick"))), e.now(), uid),
    )
    e.note(q, uid, "giveaway", gid)
    return gid


def finish_now(q, uid, gid):
    e.authorize(e.role(uid) == "hood")
    e.require(
        q("UPDATE giveaways SET ends=? WHERE id=? AND status='live'", (e.now(), gid)).rowcount,
        "Розыгрыш уже завершён",
    )
    e.note(q, uid, "giveaway finish", gid)


def cancel(q, uid, gid):
    e.authorize(e.role(uid) == "hood")
    e.require(
        q(
            "UPDATE giveaways SET status='cancelling' WHERE id=? AND status IN ('new','live')",
            (gid,),
        ).rowcount,
        "Розыгрыш уже завершён",
    )
    e.note(q, uid, "giveaway cancel", gid)


def listing(q):
    out = e.rows(
        q,
        """SELECT g.*, (SELECT COUNT(*) FROM giveaway_entries x WHERE x.giveaway=g.id) AS entries
           FROM giveaways g ORDER BY g.created DESC LIMIT 30""",
    )
    for g in out:
        names = []
        if g["status"] == "done":
            for uid in filter(None, g["result"].split(",")):
                row = q("SELECT username FROM giveaway_entries WHERE giveaway=? AND tg=?", (g["id"], int(uid))).fetchone()
                names.append("@" + row[0] if row and row[0] else "ID " + uid)
        g["winner_names"] = names
    return out


def join(q, uid, username, gid):
    """Register a participant. The caller has checked the channel subscription."""
    g = q("SELECT status,ends,need_kick FROM giveaways WHERE id=?", (gid,)).fetchone()
    if not g or g[0] != "live" or g[1] <= e.now():
        return "Розыгрыш уже завершён"
    if e.banned(q, uid):
        return "Аккаунт заблокирован"
    if g[2] and not q("SELECT 1 FROM links WHERE tg=?", (uid,)).fetchone():
        return "Сначала подключите Kick в приложении @" + main.bot_username()
    e.member(q, uid)
    added = q(
        "INSERT INTO giveaway_entries VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
        (gid, uid, username or "", e.now()),
    ).rowcount
    return "Вы участвуете! Удачи 🍀" if added else "Вы уже участвуете"


def when(ts):
    return datetime.fromtimestamp(ts, e.MSK).strftime("%d.%m в %H:%M МСК")


def prize_line(g):
    parts = [html.escape(g["prize"])] if g["prize"] else []
    if g["coins"]:
        parts.append(f"{g['coins']:,} {e.coins_word(g['coins'])}".replace(",", " "))
    return " + ".join(parts)


def name(uid, username):
    if username:
        return "@" + html.escape(username)
    return f'<a href="tg://user?id={uid}">участник {uid}</a>'


MEDALS = ("🥇", "🥈", "🥉")
BANNER = "/art/giveaway-banner.jpg"


def post(g, winners=None, premium=False):
    """The channel caption (photo captions hold 1024 characters)."""
    em = lambda c: main.emoji(c, premium)  # noqa: E731
    title = html.escape(g["title"]) or "Розыгрыш"
    lines = [f"{em('🎰')} <b>РОЗЫГРЫШ · {title.upper()}</b>", ""]
    lines += [
        f"🎁 Приз: <b>{prize_line(g)}</b>",
        f"{em('💼')} Победителей: <b>{g['winners']}</b>",
    ]
    if winners is None:
        # Works for channels and groups alike: the bot checks membership in this chat.
        rules = [f"подписка на {g['channel']}" if g["channel"].startswith("@") else "участие в этом чате"]
        if g["need_kick"]:
            rules.append(f"Kick подключён в @{main.bot_username()}")
        lines += [
            f"⏰ Итоги: <b>{when(g['ends'])}</b>",
            "",
            "<b>Условия</b>",
            "<blockquote>" + "\n".join("✅ " + r for r in rules) + "</blockquote>",
            "👇 Жмите «Участвовать» — бот проверит условия",
        ]
    elif winners:
        support = ", ".join("@" + u for u in e.support_contacts())
        footer = "🎉 Поздравляем! " + (f"За призом пишите в поддержку {support}" if support else "Мы свяжемся с вами.")
        shown = [f"{MEDALS[i] if i < 3 else f'{i + 1}.'} {name(u, n)}" for i, (u, n) in enumerate(winners)]
        # Long winner lists are cut so the caption stays under Telegram's limit.
        while shown and len("\n".join(lines + shown + [footer])) > 900:
            shown.pop()
        rest = len(winners) - len(shown)
        body = "\n".join(shown) + (f"\n…и ещё {rest}" if rest else "")
        lines += ["", "🏆 <b>ПОБЕДИТЕЛИ</b>", "<blockquote>" + body + "</blockquote>", footer]
    else:
        lines += ["", "Розыгрыш завершён: участников не было."]
    return "\n".join(lines)


async def send_post(http, chat, g, markup):
    """New post: the banner with the caption; premium emoji first, plain if Telegram refuses."""
    for premium in (True, False):
        try:
            return await main.telegram(
                http, "sendPhoto", chat_id=chat, photo=main.BASE + BANNER,
                caption=post(g, premium=premium), parse_mode="HTML", reply_markup=markup,
            )
        except RuntimeError:
            if not premium:
                # No reachable banner (local run): a text post still works.
                return await main.telegram(
                    http, "sendMessage", chat_id=chat, text=post(g), parse_mode="HTML", reply_markup=markup,
                )


async def edit_post(http, g, text_for):
    """Rewrite a post; photo posts take a caption, older text posts take text."""
    for premium in (True, False):
        for method, field in (("editMessageCaption", "caption"), ("editMessageText", "text")):
            try:
                await main.telegram(
                    http, method, chat_id=g["channel"], message_id=g["message_id"],
                    parse_mode="HTML", **{field: text_for(premium)},
                )
                return
            except RuntimeError:
                pass


def button(gid, count):
    label = "🎉 Участвовать" + (f" · {count}" if count else "")
    return {"inline_keyboard": [[{"text": label, "callback_data": "gw:" + gid, "style": "success"}]]}


async def subscribed(http, channel, uid):
    try:
        m = await main.telegram(http, "getChatMember", chat_id=channel, user_id=uid)
    except RuntimeError:
        return False
    return m.get("status") in MEMBER or bool(m.get("is_member"))


async def on_click(http, cq):
    """Callback from the channel post's button."""
    gid = cq["data"][3:]
    uid = cq["from"]["id"]
    with transaction(main.DB) as q:
        g = q("SELECT channel FROM giveaways WHERE id=?", (gid,)).fetchone()
    if not g:
        text = "Розыгрыш не найден"
    elif not await subscribed(http, g[0], uid):
        text = "Подпишитесь на канал или вступите в группу, чтобы участвовать"
    else:
        with transaction(main.DB, write=True) as q:
            text = join(q, uid, cq["from"].get("username", ""), gid)
    await main.telegram(
        http, "answerCallbackQuery", callback_query_id=cq["id"], text=text, show_alert=True
    )


async def draw(http, g):
    with transaction(main.DB) as q:
        entries = q(
            "SELECT tg,username FROM giveaway_entries WHERE giveaway=? ORDER BY created", (g["id"],)
        ).fetchall()
        entries = [(u, n) for u, n in entries if not e.banned(q, u)]
    secrets.SystemRandom().shuffle(entries)
    picked = []
    # Winners must still be subscribed when the draw happens.
    for uid, username in entries:
        if len(picked) == g["winners"]:
            break
        if await subscribed(http, g["channel"], uid):
            picked.append((uid, username))
    with transaction(main.DB, write=True) as q:
        if not q(
            "UPDATE giveaways SET status='done',result=? WHERE id=? AND status='drawing'",
            (",".join(str(u) for u, _ in picked), g["id"]),
        ).rowcount:
            return
        for uid, _ in picked:
            if g["coins"]:
                e.entry(q, f"giveaway:{g['id']}:{uid}", uid, g["coins"], 0, "Розыгрыш: " + g["title"])
            e.notify(
                q,
                f"gw-win:{g['id']}:{uid}",
                uid,
                f"🏆 Вы выиграли в розыгрыше «{g['title']}»! Приз: {re.sub('<[^>]+>', '', prize_line(g))}. "
                + (
                    "Напишите в поддержку: " + ", ".join("@" + s for s in e.support_contacts())
                    if e.support_contacts()
                    else "Мы свяжемся с вами в Telegram."
                ),
            )
        names = ", ".join(("@" + n) if n else f"ID {u}" for u, n in picked) or "нет участников"
        e.notify_mods(
            q,
            "gw-done:" + g["id"],
            f"Розыгрыш «{g['title']}» завершён · участников {len(entries)} · победители: {names}",
        )
    if g["message_id"]:
        await edit_post(http, g, lambda p: post(g, picked, p))


async def tick(http):
    with transaction(main.DB) as q:
        todo = e.rows(
            q,
            """SELECT g.*, (SELECT COUNT(*) FROM giveaway_entries x WHERE x.giveaway=g.id) AS entries
               FROM giveaways g WHERE g.status IN ('new','live','cancelling') ORDER BY g.created""",
        )
    for g in todo:
        if g["status"] == "new":
            with transaction(main.DB, write=True) as q:
                if not q("UPDATE giveaways SET status='posting' WHERE id=? AND status='new'", (g["id"],)).rowcount:
                    continue
            try:
                msg = await send_post(http, g["channel"], g, button(g["id"], 0))
                state, mid, error = "live", msg["message_id"], ""
                link = f"https://t.me/{g['channel'][1:]}/{mid}" if g["channel"].startswith("@") else ""
                with transaction(main.DB, write=True) as q:
                    import social

                    social.broadcast(q, "gw-new:" + g["id"], f"🎰 Новый розыгрыш: {g['title']}\n💸 Приз: {html.unescape(re.sub('<[^>]+>', '', prize_line(g)))}\n💼 Победителей: {g['winners']} · итоги {when(g['ends'])}" + (f"\n📱 {link}" if link else ""))
            except Exception as ex:  # no access to the channel: show it in the admin
                state, mid, error = "error", None, str(ex)[:200]
            with transaction(main.DB, write=True) as q:
                q(
                    "UPDATE giveaways SET status=?,message_id=?,result=?,shown=0 WHERE id=?",
                    (state, mid, error, g["id"]),
                )
        elif g["status"] == "cancelling":
            with transaction(main.DB, write=True) as q:
                q("UPDATE giveaways SET status='cancelled' WHERE id=?", (g["id"],))
            if g["message_id"]:
                await edit_post(http, g, lambda p: f"🎁 <b>{html.escape(g['title'])}</b>\n\nРозыгрыш отменён.")
        elif g["ends"] <= e.now():
            with transaction(main.DB, write=True) as q:
                if not q("UPDATE giveaways SET status='drawing' WHERE id=? AND status='live'", (g["id"],)).rowcount:
                    continue
            g["status"] = "drawing"
            await draw(http, g)
        elif g["entries"] != g["shown"] and g["message_id"]:
            # Keep the participant counter on the button fresh, at most once per pass.
            try:
                await main.telegram(
                    http, "editMessageReplyMarkup", chat_id=g["channel"], message_id=g["message_id"],
                    reply_markup=button(g["id"], g["entries"]),
                )
            except RuntimeError:
                pass
            with transaction(main.DB, write=True) as q:
                q("UPDATE giveaways SET shown=? WHERE id=?", (g["entries"], g["id"]))
