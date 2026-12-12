import base64
import re
import time

import economy as e
import main
from storage import transaction


def payment(q, uid, payload, currency, amount, charge=None):
    c = q(
        "SELECT price,detail,status FROM cases WHERE id=? AND tg=? AND kind='stars'",
        (payload, uid),
    ).fetchone()
    if not c or amount != c[0] or currency != "XTR":
        return False
    if not charge:
        # A banned account cannot start a new payment; a finished one is still credited.
        return c[2] == "waiting" and e.flag("stars") and not e.banned(q, uid) and not e.paused(q)
    if c[2] in ("waiting", "done") and e.entry(
        q, "stars:" + charge, uid, int(c[1]), 0, "Покупка за Stars", ref=payload
    ):
        q("UPDATE cases SET status='done' WHERE id=?", (payload,))
    return True


def lookup_ids(q, raw):
    """Accounts matching a Telegram ID, @username, Kick nickname or Kick ID."""
    raw = raw.strip().lstrip("@")
    found = []
    if raw.isdigit() and len(raw) <= 18:
        found += [r[0] for r in q("SELECT tg FROM members WHERE tg=?", (int(raw),))]
        found += [r[0] for r in q("SELECT tg FROM links WHERE kick=?", (int(raw),))]
    elif re.fullmatch(r"[A-Za-z0-9_.-]{2,32}", raw):
        found += [r[0] for r in q("SELECT tg FROM members WHERE LOWER(username)=LOWER(?)", (raw,))]
        found += [r[0] for r in q("SELECT tg FROM links WHERE LOWER(name)=LOWER(?)", (raw,))]
    return list(dict.fromkeys(found))[:5]


def card(q, uid):
    """Everything a moderator asks about one viewer, as HTML."""
    esc = main.escape
    username, inviter, banned, chat_msgs, ever = q(
        "SELECT username,inviter,banned,chat_msgs,ever_linked FROM members WHERE tg=?", (uid,)
    ).fetchone()
    link = q("SELECT name,kick FROM links WHERE tg=?", (uid,)).fetchone()
    have, hold = e.balance(q, uid)
    earned, spent, last = q(
        "SELECT COALESCE(SUM(CASE WHEN amount>0 THEN amount END),0),"
        "COALESCE(-SUM(CASE WHEN amount<0 THEN amount END),0),MAX(created) FROM ledger WHERE tg=?",
        (uid,),
    ).fetchone()
    refs, good = q(
        "SELECT COUNT(*),COALESCE(SUM(qualified),0) FROM members WHERE inviter=?", (uid,)
    ).fetchone()
    who = lambda t, n: (f"@{esc(n)} · <code>{t}</code>" if n else f"<code>{t}</code>")
    lines = [f"💼 <b>{who(uid, username)}</b>"]
    if link:
        lines.append(f"🟩 Kick: <b>{esc(link[0])}</b> · <code>{link[1]}</code>")
    else:
        lines.append("🟩 Kick: не привязан" + (" (был привязан раньше)" if ever else ""))
    lines.append(f"🪙 Баланс: <b>{have}</b> {e.coins_word(have)}" + (f" (ещё {hold} в заявках)" if hold else ""))
    lines.append(f"📈 Всего заработал: {int(earned)} · потратил: {int(spent)}")
    if inviter:
        name = q("SELECT username FROM members WHERE tg=?", (inviter,)).fetchone()
        lines.append("🃏 Пригласил его: " + who(inviter, name[0] if name else ""))
    else:
        lines.append("🃏 Пришёл сам, без реферальной ссылки")
    lines.append(f"🎲 Рефералов: {refs}" + (f", засчитано {int(good)}" if refs else ""))
    lines.append(f"📱 Сообщений в чате Kick: {chat_msgs}")
    if last:
        lines.append("⏰ Последнее начисление: " + time.strftime("%d.%m.%Y %H:%M", time.gmtime(int(last) + 3 * 3600)) + " МСК")
    if banned:
        lines.append(f"⛔ Заблокирован: {esc(banned)}")
    return "\n".join(lines)


async def reply(http, uid, text):
    for premium in (True, False):
        body = text
        for char in main.PREMIUM:
            body = body.replace(char, main.emoji(char, premium))
        try:
            await main.telegram(http, "sendMessage", chat_id=uid, text=body, parse_mode="HTML")
            return
        except RuntimeError:
            if not premium:
                raise


async def lookup(http, uid, raw):
    with transaction(main.DB) as q:
        found = lookup_ids(q, raw)
        cards = [card(q, t) for t in found]
    if not raw.strip():
        cards = ["Пришлите Telegram ID, @юзернейм, ник на Kick или Kick ID — покажу аккаунт."]
    elif not cards:
        cards = [f"Никого не нашёл по «{main.escape(raw.strip())}». Можно искать по Telegram ID, @юзернейму, нику на Kick или Kick ID."]
    for text in cards:
        await reply(http, uid, text)


async def handle(http, update):
    cq = update.get("callback_query")
    if cq:
        if str(cq.get("data", "")).startswith("gw:"):
            import giveaways

            await giveaways.on_click(http, cq)
        return True
    checkout = update.get("pre_checkout_query")
    if checkout:
        with transaction(main.DB) as q:
            ok = payment(
                q,
                checkout["from"]["id"],
                checkout["invoice_payload"],
                checkout["currency"],
                checkout["total_amount"],
            )
        params = (
            {} if ok else {"error_message": "Счёт недоступен. Откройте магазин заново."}
        )
        await main.telegram(
            http,
            "answerPreCheckoutQuery",
            pre_checkout_query_id=checkout["id"],
            ok=ok,
            **params,
        )
        return True
    msg = update.get("message", {})
    if msg.get("chat", {}).get("type") != "private":
        return False
    uid = msg["chat"]["id"]
    paid = msg.get("successful_payment")
    if paid:
        with transaction(main.DB, write=True) as q:
            payment(
                q,
                uid,
                paid["invoice_payload"],
                paid["currency"],
                paid["total_amount"],
                paid["telegram_payment_charge_id"],
            )
        return True
    body = msg.get("text") or msg.get("caption", "")
    if body.startswith("/start"):
        with transaction(main.DB, write=True) as q:
            q("DELETE FROM bot_context WHERE tg=?", (uid,))
        return False
    with transaction(main.DB) as q:
        ctx = q("SELECT ref FROM bot_context WHERE tg=?", (uid,)).fetchone()
    original = msg.get("reply_to_message", {})
    if original.get("from", {}).get("id") == int(main.BOT.split(":")[0] or 0):
        ref = re.search(
            r"Обращение ([a-f0-9]{16})",
            original.get("text") or original.get("caption", ""),
        )
        if ref:
            ctx = (ref[1],)
    staff = e.staff(uid)
    command = body.split(maxsplit=1)
    if staff and command and command[0].split("@")[0] in ("/stop", "/off", "/resume", "/on"):
        on = command[0].split("@")[0] in ("/stop", "/off")
        with transaction(main.DB, write=True) as q:
            e.set_paused(q, uid, on, command[1] if len(command) == 2 else "")
            reason = e.paused(q)
        await reply(
            http,
            uid,
            f"⏸ <b>Бот остановлен</b>: {main.escape(reason)}\n\nЗрители видят экран техработ, монеты и выплаты не идут. "
            "Вам, Hood и админам всё доступно для проверки.\n\nЗапустить снова: /on"
            if on
            else "▶️ <b>Бот снова работает</b> для всех.\n\nОстановить: /off причина",
        )
        return True
    if staff and command and command[0].split("@")[0] in ("/user", "/find", "/id"):
        await lookup(http, uid, command[1] if len(command) == 2 else "")
        return True
    if staff and not ctx and body and not body.startswith("/") and len(body) <= 40 and " " not in body.strip():
        # Staff can just paste an ID or a name to see whose account it is.
        await lookup(http, uid, body)
        return True
    if not ctx or not (body or msg.get("photo")):
        return False
    image = ""
    if msg.get("photo"):
        versions = [v for v in msg["photo"] if v.get("file_size", 0) < 1000000]
        if not versions:
            await main.telegram(
                http,
                "sendMessage",
                chat_id=uid,
                text="Пришлите уменьшенную фотографию.",
            )
            return True
        file = await main.telegram(http, "getFile", file_id=versions[-1]["file_id"])
        async with http.get(main.file_base() + file["file_path"]) as r:
            r.raise_for_status()
            image = (
                "data:image/jpeg;base64," + base64.b64encode(await r.read()).decode()
            )
    with transaction(main.DB, write=True) as q:
        e.add_message(
            q,
            uid,
            ctx[0],
            body,
            e.photo(q, image) if image else "",
            f"tg:{uid}:{msg['message_id']}",
        )
    return True
