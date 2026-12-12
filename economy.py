"""Atomic application operations shared by Telegram, webhooks and the Mini App."""

import base64
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

MSK = timezone(timedelta(hours=3))
EVENTS = (
    "chat.message.sent",
    "livestream.status.updated",
    "channel.followed",
    "channel.reward.redemption.updated",
)
PRODUCTS = {
    "nft": "Случайный NFT",
    "usdt": "Выплата USDT",
    "cashcase": "Денежный кейс",
    "bonus": "Бонуска на стриме",
    "stars": "Монеты за Stars",
    "tgprem": "Telegram Premium",
    "prefix": "Префикс в чате ТГ",
    "unban": "Разбан в чате",
    "vip": "Випка в чате Kick",
    "bear": "Мишка с росписью",
    "secretnft": "Секретный NFT",
    "tgcase": "Кейс Телеграма",
    "depcase": "Кейс к депозиту",
    "donate": "Донат на стрим",
}
# Rewards Hood hands out by hand; they show once they have a price, no env switch needed.
MANUAL = ("nft", "tgprem", "prefix", "unban", "vip", "bear", "secretnft")
PREMIUM_MONTHS = (3, 6, 12)
UNBAN_WHERE = {"kick": "Kick", "tg": "Telegram"}
NUMERIC = (
    "case_min",
    "case_max",
    "friend_bonus",
    "nft_price",
    "usdt_price",
    "usdt_cents",
    "stars_price",
    "stars_coins",
    "cashcase_price",
    "cashcase_max_cents",
    "cashcase_min_cents",
    "cashcase_cost_cents",
    "coins_per_usd",
    "cashcase_rtp",
    "bonus_price",
    "bonus3200_price",
    "bonus4800_price",
    "friend_goal",
    "friend_goal_bonus",
    "goal_case_min",
    "goal_case_max",
    "cashcase_bonus_chance",
    "cashcase_bonus3200_chance",
    "cashcase_bonus4800_chance",
    "tgprem3_price",
    "tgprem6_price",
    "tgprem12_price",
    "prefix_price",
    "unban_price",
    "vip_price",
    "bear_price",
    "secretnft_price",
    "tgcase_price",
    "depcase_price",
    "donate_price",
    "donate_auto",
    "donate_voice",
)
BONUS_NOMINALS = (1600, 3200, 4800)


def bonus_chances(cfg):
    """Chance, in percent, of each bonus nominal dropping from the money case."""
    keys = {1600: "cashcase_bonus_chance", 3200: "cashcase_bonus3200_chance", 4800: "cashcase_bonus4800_chance"}
    return {n: min(100, max(0, cfg.get(keys[n], 0))) for n in BONUS_NOMINALS}


def parse_prizes(raw):
    """'5 10 15, 100' USDT -> sorted cents; raises on junk."""
    parts = [x for x in re.split(r"[\s,;]+", str(raw or "").strip()) if x]
    require(len(parts) <= 20, "Выигрышей: не больше 20")
    out = set()
    for x in parts:
        require(re.fullmatch(r"\d{1,5}(\.\d{1,2})?", x), "Выигрыши: числа в USDT через пробел, например 5 10 15")
        cents = round(float(x) * 100)
        require(1 <= cents <= 10**6, "Выигрыш от 0.01 до 10000 USDT")
        out.add(cents)
    return sorted(out)
PRICES = tuple(k for k in NUMERIC if k.endswith("_price"))


def support_contacts():
    """Usernames viewers can write to about prizes; empty until the support account is ready."""
    raw = os.getenv("SUPPORT_USERNAMES", "")
    return [x.strip().lstrip("@") for x in raw.split(",") if re.fullmatch(r"@?[A-Za-z0-9_]{4,32}", x.strip())]


def who(q, uid):
    """@username when Telegram gave one, else the numeric ID."""
    row = q("SELECT username FROM members WHERE tg=?", (uid,)).fetchone()
    return "@" + row[0] if row and row[0] else f"Telegram {uid}"


UPX = {
    "url": "https://up-click-me.top/thgv6qa5c",
    "promo": "HOODBONUS24",
    "instruction": "Зарегистрируйтесь на UP-X по ссылке задания после нажатия «Начать» и введите промокод. "
    "Пришлите скриншот профиля с датой регистрации и ID аккаунта.",
}


def now():
    return int(time.time())


def token():
    return secrets.token_hex(8)


def owner_ids():
    """Hood plus OWNER_IDS: full access, same as Hood."""
    extra = {x.strip() for x in os.getenv("OWNER_IDS", "").split(",") if x.strip().isdigit()}
    return {os.getenv("HOOD_ID", "6865197106")} | extra


def admin_ids():
    return {x.strip() for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}


def coins_word(n):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return "монета"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "монеты"
    return "монет"


def price_ids():
    """Telegram IDs that may change shop prices and nothing else."""
    raw = os.getenv("PRICE_IDS", "123456789")
    return {x.strip() for x in raw.split(",") if x.strip().isdigit()}


def role(uid):
    if str(uid) in owner_ids():
        return "hood"
    if str(uid) in admin_ids():
        return "admin"
    if str(uid) == os.getenv("TECH_ID"):
        return "tech"
    if str(uid) in price_ids():
        return "prices"
    return "viewer"


def support(uid):
    """The tech admin answers tickets, even when also listed in ADMIN_IDS."""
    return bool(os.getenv("TECH_ID")) and str(uid) == os.getenv("TECH_ID")


def moderator(uid):
    """Hood and admins check screenshots, deposits and orders and can ban."""
    return role(uid) in ("hood", "admin")


def staff(uid):
    """Who may stop and start the bot: Hood, admins and the tech admin."""
    return role(uid) in ("hood", "admin", "tech")


def paused(q):
    """Emergency stop: the reason while the bot is stopped, else ""."""
    row = q("SELECT value FROM settings WHERE name='paused'").fetchone()
    value = json.loads(row[0]) if row else ""
    return value if isinstance(value, str) else ""


def set_paused(q, uid, on, reason=""):
    authorize(staff(uid))
    reason = " ".join(str(reason or "").split())[:200] or "Технические работы"
    value = reason if on else ""
    q(
        "INSERT INTO settings VALUES('paused',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
        (json.dumps(value),),
    )
    note(q, uid, "pause" if on else "resume", reason if on else "")
    text_ = (f"⏸ Бот остановлен: {reason}\nКто: {who(q, uid)}" if on else f"▶️ Бот снова работает\nКто: {who(q, uid)}")
    for mod in sorted(owner_ids() | admin_ids() | ({os.getenv("TECH_ID")} if os.getenv("TECH_ID") else set())):
        if mod.isdigit() and int(mod) != uid:
            notify(q, f"pause:{now()}:{mod}", int(mod), text_)


def moderators():
    return sorted(owner_ids() | admin_ids())


def notify_mods(q, key, body, ref=""):
    for mod in moderators():
        notify(q, f"{key}:{mod}", mod, body, ref)


def banned(q, uid):
    """The ban reason, or an empty string."""
    row = q("SELECT banned FROM members WHERE tg=?", (uid,)).fetchone()
    return row[0] if row and row[0] else ""


def require(ok, message="Действие недоступно"):
    if not ok:
        raise web.HTTPBadRequest(text=message)


def authorize(ok):
    if not ok:
        raise web.HTTPForbidden(text="Недостаточно прав")


def flag(name):
    enabled = os.getenv("ENABLE_" + name.upper()) == "1"
    if name == "usdt" and os.getenv("XROCKET_MODE", "testnet") != "testnet":
        return (
            enabled
            and os.getenv("XROCKET_MODE") == "live"
            and os.getenv("MONEY_LIVE_APPROVED") == "1"
        )
    if name == "stars" and os.getenv("TELEGRAM_TEST") != "1":
        return enabled and os.getenv("MONEY_LIVE_APPROVED") == "1"
    if name in ("registration_tasks", "cashcase", "bonus"):
        return enabled and os.getenv("TEST_ECONOMY") == "1"
    return enabled


def rows(q, sql, args=()):
    cursor = q(sql, args)
    fields = [d[0] for d in cursor.description]
    return [dict(zip(fields, r)) for r in cursor.fetchall()]


def integer(v, minimum=0):
    require(type(v) is int and minimum <= v <= 10**9, "Проверьте сумму или количество")
    return v


def link(v):
    require(
        isinstance(v, str)
        and len(v) <= 1500
        and (not v or (urlsplit(v).scheme == "https" and urlsplit(v).hostname)),
        "Нужна HTTPS-ссылка",
    )
    return v


def text(v, limit=1000):
    require(isinstance(v, str) and 0 < len(v.strip()) <= limit, "Проверьте текст")
    return v.strip()


def photo(q, v):
    require(isinstance(v, str) and len(v) < 1600000, "Изображение слишком большое")
    match = re.fullmatch(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)", v)
    require(match, "Нужен JPG, PNG или WebP")
    try:
        raw = base64.b64decode(match[2], validate=True)
    except ValueError:
        raise web.HTTPBadRequest(text="Ошибка изображения")
    require(
        raw.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))
        or raw[:4] == b"RIFF"
        and raw[8:12] == b"WEBP",
        "Формат изображения не поддерживается",
    )
    key = token()
    q("INSERT INTO media VALUES(?,?)", (key, v))
    return key


def add_column(q, table, column, ddl):
    """Add a column to an existing table once; True when it was just added."""
    if os.getenv("DATABASE_URL"):
        exists = q(
            "SELECT 1 FROM information_schema.columns WHERE table_name=? AND column_name=?",
            (table, column),
        ).fetchone()
    else:
        exists = any(r[1] == column for r in q(f"PRAGMA table_info({table})"))
    if not exists:
        q(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    return not exists


def setup(q):
    for sql in Path(__file__).with_name("schema.sql").read_text().split(";"):
        if sql.strip():
            q(sql)
    # Screenshot tasks can also ask for the viewer's account ID on the platform.
    if add_column(q, "tasks", "ask_id", "INTEGER NOT NULL DEFAULT 0"):
        q("UPDATE tasks SET ask_id=1 WHERE gated=1 AND kind='screen'")
    add_column(q, "cases", "account", "TEXT NOT NULL DEFAULT ''")
    # Ban reason for twinks; empty means not banned.
    add_column(q, "members", "banned", "TEXT NOT NULL DEFAULT ''")
    add_column(q, "members", "username", "TEXT NOT NULL DEFAULT ''")
    # Notification types the viewer switched off, and chat messages for achievements.
    add_column(q, "members", "mute", "TEXT NOT NULL DEFAULT ''")
    add_column(q, "members", "chat_msgs", "INTEGER NOT NULL DEFAULT 0")
    add_column(q, "promos", "note", "TEXT NOT NULL DEFAULT ''")
    add_column(q, "promos", "amount", "BIGINT NOT NULL DEFAULT 0")
    # Optional cap on confirmed completions (an advertiser buys N launches); 0 means no cap.
    add_column(q, "tasks", "cap", "INTEGER NOT NULL DEFAULT 0")
    # Where Hood sends a bonus payout: "TRC20:T..." or "BEP20:0x...".
    add_column(q, "cases", "wallet", "TEXT NOT NULL DEFAULT ''")
    # Coins per deposit tier on a project, as JSON {"100": coins, ...}; empty switches deposits off.
    add_column(q, "tasks", "dep_tiers", "TEXT NOT NULL DEFAULT ''")
    # Projects (partner platforms) carry a promo code the viewer copies.
    if add_column(q, "tasks", "promo", "TEXT NOT NULL DEFAULT ''"):
        # Fill the UP-X draft once, only if Hood has not set a link for it yet.
        q(
            "UPDATE tasks SET url=?,promo=?,instruction=? WHERE title='UP-X' AND gated=1 AND url=''",
            (UPX["url"], UPX["promo"], UPX["instruction"]),
        )
    if q("INSERT INTO deployments VALUES(1) ON CONFLICT DO NOTHING").rowcount:
        q("INSERT INTO members(tg,ever_linked) SELECT tg,1 FROM links")
        q("INSERT INTO kick_owners SELECT kick,tg FROM links")
        q("INSERT INTO channels(id,slug,enabled) VALUES(67350895,'hoodhq',1)")
        generic = {
            "url": "",
            "promo": "",
            "instruction": "Новая регистрация после начала задания по любой ссылке. Пришлите скриншот с датой регистрации и ID аккаунта.",
        }
        for name in ("UP-X", "MoneyX", "BZGame"):
            draft = UPX if name == "UP-X" else generic
            q(
                "INSERT INTO tasks(id,title,instruction,url,kind,target,reward,period,enabled,archived,gated,ask_id,promo) VALUES(?,?,?,?,?,?,?,?,0,0,1,1,?)",
                (
                    token(),
                    name,
                    draft["instruction"],
                    draft["url"],
                    "screen",
                    "",
                    0,
                    "once",
                    draft["promo"],
                ),
            )


def member(q, uid, inviter=None):
    if (
        inviter == uid
        or not q("SELECT 1 FROM members WHERE tg=?", (inviter,)).fetchone()
    ):
        inviter = None
    if (
        q("INSERT INTO members(tg,inviter) VALUES(?,?) ON CONFLICT DO NOTHING", (uid, inviter)).rowcount
        and inviter
    ):
        notify(q, f"friend-new:{inviter}:{uid}", inviter, "👋 По вашей ссылке пришёл новый друг. Бонус придёт, когда он выполнит первое задание")


def settings(q):
    return {k: json.loads(v) for k, v in q("SELECT name,value FROM settings")}


def entry(q, key, uid, delta, hold, reason, status="Зачислено", ref=""):
    if delta > 0 and not key.startswith(("settle:", "stars:")) and banned(q, uid):
        return 0
    added = q(
        "INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
        (key, uid, delta, hold, reason, status, ref, now()),
    ).rowcount
    if added and delta > 0:
        friend_goal(q, uid)
    return added


def earned(q, uid):
    """Coins a viewer earned: credits, minus purchases (Stars) and refunds of their own orders."""
    return int(
        q(
            # Patterns go as parameters: a literal % breaks psycopg's placeholders in production.
            """SELECT COALESCE(SUM(amount),0) FROM ledger WHERE tg=? AND amount>0
             AND key NOT LIKE ? AND key NOT LIKE ?""",
            (uid, "stars:%", "settle:%"),
        ).fetchone()[0]
    )


def friend_goal(q, uid):
    """Pay the inviter once when a friend has earned the goal amount of coins."""
    cfg = settings(q)
    goal, bonus = cfg.get("friend_goal", 0), cfg.get("friend_goal_bonus", 0)
    low, high = cfg.get("goal_case_min", 0), cfg.get("goal_case_max", 0)
    has_case = 0 < low <= high
    if not (goal > 0 and (bonus > 0 or has_case)):
        return
    row = q("SELECT inviter FROM members WHERE tg=?", (uid,)).fetchone()
    if not (row and row[0] and not banned(q, uid) and earned(q, uid) >= goal):
        return
    if q("SELECT 1 FROM ledger WHERE key=?", (f"friend-goal:{uid}",)).fetchone():
        return
    # A case: a random amount between the cheap and the expensive end, once per friend.
    amount = bonus + (low + secrets.randbelow(high - low + 1) if has_case else 0)
    entry(
        q,
        f"friend-goal:{uid}",
        row[0],
        amount,
        0,
        f"Кейс за друга: он заработал {goal} монет" if has_case else f"Друг заработал {goal} монет",
    )


def balance(q, uid):
    totals = q(
        "SELECT COALESCE(SUM(amount),0),COALESCE(SUM(hold),0) FROM ledger WHERE tg=?",
        (uid,),
    ).fetchone()
    return tuple(map(int, totals))


def referrals(q, uid):
    parent, qualified, kick = q(
        "SELECT inviter,qualified,case_kick FROM members WHERE tg=?", (uid,)
    ).fetchone()
    if not (parent and kick) or banned(q, uid):
        return
    cfg = settings(q)
    low, high = cfg.get("case_min", 0), cfg.get("case_max", 0)
    if 0 < low <= high:
        for who in (uid, parent):
            entry(
                q,
                f"friend-case:{uid}:{who}",
                who,
                low + secrets.randbelow(high - low + 1),
                0,
                "Реферальный кейс",
            )
    if qualified and cfg.get("friend_bonus"):
        entry(
            q,
            f"friend-bonus:{uid}",
            parent,
            cfg["friend_bonus"],
            0,
            "Друг выполнил первое задание",
        )


def qualify(q, uid):
    q("UPDATE members SET qualified=1 WHERE tg=?", (uid,))
    referrals(q, uid)


def exchanges(q, uid, kick):
    q(
        """UPDATE kick_redemptions SET telegram_id=? WHERE kick_id=? AND telegram_id IS NULL
         AND EXISTS(SELECT 1 FROM links WHERE tg=? AND kick=?)""",
        (uid, kick, uid, kick),
    )
    sql = """SELECT r.redemption_id,t.amount FROM kick_redemptions r JOIN exchange_terms t ON t.redemption=r.redemption_id
           WHERE r.telegram_id=? AND t.amount>0 AND NOT EXISTS(SELECT 1 FROM ledger l WHERE l.key='exchange:' || r.redemption_id)"""
    for rid, amount in q(sql, (uid,)).fetchall():
        entry(q, "exchange:" + rid, uid, amount, 0, "Обмен баллов Kick")
        qualify(q, uid)


def linked(q, uid, kick):
    member(q, uid)
    fresh = q(
        "INSERT INTO kick_owners VALUES(?,?) ON CONFLICT DO NOTHING", (kick, uid)
    ).rowcount
    if fresh:
        q("UPDATE members SET case_kick=? WHERE tg=? AND ever_linked=0", (kick, uid))
    q("UPDATE members SET ever_linked=1 WHERE tg=?", (uid,))
    referrals(q, uid)
    exchanges(q, uid, kick)


def notify(q, key, uid, body, ref=""):
    if uid:
        q(
            "INSERT INTO notices(key,tg,body,ref,created) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",
            (key, uid, body, ref, now()),
        )


def find_member(q, who_text):
    """A viewer by Telegram ID or @username, as moderators type it."""
    raw = str(who_text or "").strip().lstrip("@")
    if raw.isdigit():
        row = q("SELECT tg FROM members WHERE tg=?", (int(raw),)).fetchone()
    else:
        require(re.fullmatch(r"[A-Za-z0-9_]{4,32}", raw), "Укажите @юзернейм или Telegram ID")
        row = q("SELECT tg FROM members WHERE LOWER(username)=LOWER(?)", (raw,)).fetchone()
    require(row, "Такой зритель ещё не заходил в бота")
    return row[0]


def grant(q, mod, who_text, amount, reason):
    """Moderator credits coins by hand (e.g. for Kick channel points they checked)."""
    authorize(moderator(mod))
    uid = find_member(q, who_text)
    require(type(amount) is int and 1 <= amount <= 100000, "Сумма: от 1 до 100 000 монет")
    reason = text(reason or "Баллы канала Kick", 100).strip() or "Баллы канала Kick"
    key = "grant:" + token()
    entry(q, key, uid, amount, 0, reason, "Начислено модератором")
    notify(q, key, uid, f"🪙 Начислено {amount} {coins_word(amount)}: {reason}")
    note(q, mod, "grant", f"{uid}:{amount}:{reason}")
    return uid


def note(q, uid, action, ref):
    q("INSERT INTO audit VALUES(?,?,?,?,?)", (token(), uid, action, ref, now()))


def get_case(q, cid):
    data = rows(q, "SELECT * FROM cases WHERE id=?", (cid,))
    if not data:
        raise web.HTTPNotFound(text="Заявка не найдена")
    return data[0]


def visible(q, uid, cid):
    c = get_case(q, cid)
    authorize(c["tg"] == uid or role(uid) in ("hood", "admin", "tech"))
    return c


def task_case(q, uid, tid):
    data = rows(
        q, "SELECT * FROM tasks WHERE id=? AND enabled=1 AND archived=0", (tid,)
    )
    require(data, "Задание отключено")
    t = data[0]
    require(not t["gated"] or flag("registration_tasks"), "Задание отключено")
    day = datetime.now(MSK).date().isoformat() if t["period"] == "daily" else "once"
    if day == "once":
        finished = q(
            "SELECT id FROM cases WHERE tg=? AND task=? AND status='done' AND kind<>'deposit' ORDER BY created LIMIT 1",
            (uid, tid),
        ).fetchone()
        if finished:
            return t, get_case(q, finished[0])
    old = q(
        "SELECT id FROM cases WHERE tg=? AND task=? AND period=?", (uid, tid, day)
    ).fetchone()
    if old:
        return t, get_case(q, old[0])
    cid = token()
    q(
        "INSERT INTO cases(id,tg,kind,title,status,created,price,task,period) VALUES(?,?,?,?,?,?,?,?,?)",
        (cid, uid, t["kind"], t["title"], "started", now(), t["reward"], tid, day),
    )
    return t, get_case(q, cid)


def task_done(q, tid):
    return q(
        "SELECT COUNT(*) FROM cases WHERE task=? AND status='done' AND kind<>'deposit'",
        (tid,),
    ).fetchone()[0]


def complete(q, c):
    capped = c.get("task") and c["kind"] != "deposit" and q(
        "SELECT cap FROM tasks WHERE id=?", (c["task"],)
    ).fetchone()
    cap = capped[0] if capped else 0
    require(not banned(q, c["tg"]), "Аккаунт заблокирован")
    if cap:
        require(task_done(q, c["task"]) < cap, "Лимит выполнений задания исчерпан")
    if q(
        "UPDATE cases SET status='done',reason='' WHERE id=? AND status IN ('started','review')",
        (c["id"],),
    ).rowcount:
        entry(q, "task:" + c["id"], c["tg"], c["price"], 0, c["title"], ref=c["id"])
        qualify(q, c["tg"])
        if cap and task_done(q, c["task"]) >= cap:
            # The last paid slot is used: close the task automatically.
            q("UPDATE tasks SET enabled=0 WHERE id=?", (c["task"],))


# Each deposit is scored on its own: the biggest tier it reaches, capped at 50 000 ₽.
DEP_TIERS = (100, 500, 1000, 2000, 4000, 8000, 16000, 32000, 50000)


def tiers(raw):
    """Parse a task's tier table into {rubles: coins}, ignoring anything malformed."""
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        data = {}
    out = {}
    for t in DEP_TIERS:
        v = data.get(str(t), 0) if isinstance(data, dict) else 0
        out[t] = v if type(v) is int and v > 0 else 0
    return out


def deposit_coins(raw, amount):
    """Coins for one deposit: the highest tier at or below the amount (max 50 000 ₽)."""
    table = tiers(raw)
    reached = [t for t in DEP_TIERS if t <= amount]
    return table[reached[-1]] if reached else 0


def submit_deposit(q, uid, tid, amount, image, request_key):
    """A viewer reports a deposit on a project; Hood verifies it by hand."""
    data = rows(
        q, "SELECT * FROM tasks WHERE id=? AND enabled=1 AND archived=0", (tid,)
    )
    require(
        data and data[0]["gated"] and any(tiers(data[0]["dep_tiers"]).values()) and flag("registration_tasks"),
        "Депозиты по этому проекту не принимаются",
    )
    t = data[0]
    registered = q(
        "SELECT account FROM cases WHERE tg=? AND task=? AND kind='screen' AND status='done'",
        (uid, tid),
    ).fetchone()
    require(registered, "Сначала дождитесь проверки регистрации")
    require(
        re.fullmatch(r"[A-Za-z0-9-]{8,80}", str(request_key)), "Неверный ключ запроса"
    )
    key = f"{uid}:deposit:{request_key}"
    old = q("SELECT id FROM cases WHERE request_key=?", (key,)).fetchone()
    if old:
        return old[0]
    amount = integer(amount, DEP_TIERS[0])
    proof = photo(q, image)
    cid = token()
    q(
        """INSERT INTO cases(id,tg,kind,title,status,created,price,detail,task,period,proof,account,request_key)
         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (cid, uid, "deposit", "Депозит · " + t["title"], "review", now(), 0,
         str(amount), tid, "deposit:" + cid, proof, registered[0], key),
    )
    notify_mods(
        q,
        "deposit:" + cid,
        f"Депозит на проверку · {t['title']}\nСумма: {amount} ₽"
        + (f"\nID аккаунта: {registered[0]}" if registered[0] else ""),
        cid,
    )
    return cid


def review_deposit(q, c, accept, amount=None, reason=""):
    """Hood credits coins for the verified amount, or rejects with a reason."""
    require(c["kind"] == "deposit" and c["status"] == "review", "Заявка уже обработана")
    if accept:
        amount = integer(amount, DEP_TIERS[0])
        table = q("SELECT dep_tiers FROM tasks WHERE id=?", (c["task"],)).fetchone()[0]
        coins = deposit_coins(table, amount)
        claimed = int(c["detail"])
        q("UPDATE cases SET price=?,detail=? WHERE id=?", (coins, str(amount), c["id"]))
        complete(q, get_case(q, c["id"]))
        reason = f"Засчитано {amount} ₽ · +{coins} монет" + (
            f" (заявлено {claimed} ₽)" if amount != claimed else ""
        )
        q("UPDATE cases SET reason=? WHERE id=?", (reason, c["id"]))
    else:
        q(
            "UPDATE cases SET status='rejected',reason=? WHERE id=?",
            (reason, c["id"]),
        )
    notify(q, "deposit-result:" + c["id"], c["tg"], f"{c['title']} · {reason}", c["id"])


def wallet(v):
    """A USDT deposit address on the viewer's platform account: TRC20 or BEP20."""
    v = str(v or "").strip()
    net, _, addr = v.partition(":")
    require(
        (net == "TRC20" and re.fullmatch(r"T[1-9A-HJ-NP-Za-km-z]{33}", addr))
        or (net == "BEP20" and re.fullmatch(r"0x[0-9a-fA-F]{40}", addr)),
        "Проверьте адрес: TRC20 начинается с T (34 знака), BEP20 — с 0x (42 знака)",
    )
    return f"{net}:{addr}"


def bonus_payout(c, result, rate):
    """Viewer's share of a bonus: half of the plus over the nominal, in ₽ and USDT."""
    nominal = int(c["detail"])
    plus = max(0, result - nominal)
    rub = plus / 2
    usdt = round(rub / rate, 2) if rate else 0
    return plus, rub, usdt


def ban(q, actor, target, reason):
    """Block a twink: no more coins or orders, open claims are closed without a prize."""
    require(type(target) is int and target > 0, "Укажите Telegram ID")
    require(target != actor and role(target) == "viewer", "Этот аккаунт нельзя заблокировать")
    reason = text(reason, 300)
    member(q, target)
    q("UPDATE members SET banned=? WHERE tg=?", (reason, target))
    closed = "Аккаунт заблокирован: " + reason
    for c in rows(
        q,
        """SELECT * FROM cases WHERE tg=? AND (
             (kind<>'usdt' AND status IN ('waiting','working','inventory'))
             OR (kind='usdt' AND status='waiting'))""",
        (target,),
    ):
        settle(q, c, False, closed)
    # Claims waiting for a check are rejected; an approved USDT payout already belongs to xRocket.
    q(
        "UPDATE cases SET status='rejected',reason=? WHERE tg=? AND status IN ('started','review')",
        (closed, target),
    )
    help_ = ", ".join("@" + u for u in support_contacts())
    notify(
        q,
        f"ban:{target}:{now()}",
        target,
        f"⛔ Вы заблокированы\nПричина: {reason}"
        + (f"\n\nЕсли это ошибка, напишите в поддержку: {help_} и пришлите ID {target}" if help_ else ""),
    )
    note(q, actor, "ban", str(target))


def unban(q, actor, target):
    require(type(target) is int and target > 0, "Укажите Telegram ID")
    q("UPDATE members SET banned='' WHERE tg=?", (target,))
    note(q, actor, "unban", str(target))


def matches(q, c):
    """Other accounts that share this claim's platform ID or payout address: twink hints."""
    found = []
    for field, label in (("account", "тот же ID на площадке"), ("wallet", "тот же адрес выплаты")):
        if c.get(field):
            for (tg,) in q(
                f"SELECT DISTINCT tg FROM cases WHERE {field}=? AND tg<>?", (c[field], c["tg"])
            ).fetchall():
                found.append({"tg": tg, "why": label, "banned": banned(q, tg)})
    inviter = q("SELECT inviter FROM members WHERE tg=?", (c["tg"],)).fetchone()
    if inviter and inviter[0]:
        found.append({"tg": inviter[0], "why": "пригласил этого пользователя", "banned": banned(q, inviter[0])})
    return found


def case_cost_cents(cfg):
    """What the money case is worth in cents: its coin price at the coins-per-dollar rate."""
    rate = cfg.get("coins_per_usd", 0)
    if rate > 0:
        return cfg.get("cashcase_price", 0) * 100 // rate
    return cfg.get("cashcase_cost_cents", 0)


# Round prize amounts in cents: the case pays these, not odd sums like 0.37.
NICE = (1, 2, 3, 5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 150, 200, 250, 300, 400, 500, 750,
        1000, 1500, 2000, 2500, 3000, 4000, 5000, 7500, 10000, 15000, 20000, 25000, 50000, 100000)


def prize_steps(low, high):
    return sorted({low, high, *(v for v in NICE if low < v < high)})


def snap(cents, steps):
    return min(steps, key=lambda v: (abs(v - cents), v))


def case_table(cfg):
    """Round prizes and their weights: each bigger prize is rarer (weight 1/v**a),
    with a chosen so the average prize is RTP% of the case cost."""
    target = case_cost_cents(cfg) * cfg.get("cashcase_rtp", 0) / 100
    listed = parse_prizes(cfg.get("cashcase_prizes", ""))
    if listed:
        steps, low, high = listed, listed[0], listed[-1]
    else:
        low = max(1, cfg.get("cashcase_min_cents", 0))
        high = cfg.get("cashcase_max_cents", 0)
        if high < low:
            return []
        steps = prize_steps(low, high)
    if target <= 0 or (listed and target < low):
        # A fixed list never pays less than its smallest prize: a cheap case would bleed money.
        return []
    if target <= low or len(steps) == 1:
        return [(low, 1.0)]
    if target >= high:
        return [(high, 1.0)]

    def table(a):
        w = [v ** -a for v in steps]
        total = sum(w)
        return [(v, x / total) for v, x in zip(steps, w)]

    def mean(a):
        return sum(v * p for v, p in table(a))

    lo, hi = 0.0, 1.0
    if mean(0) <= target:  # even equal weights pay less than the target: tilt towards big prizes
        lo, hi = -1.0, 0.0
        while mean(lo) < target and lo > -50:
            lo *= 2
        lo, hi = lo, 0.0
    else:
        while mean(hi) > target and hi < 50:
            hi *= 2
    for _ in range(60):
        mid = (lo + hi) / 2
        if mean(mid) > target:
            lo = mid
        else:
            hi = mid
    return table((lo + hi) / 2)


def cashcase_prize(cfg, roll=None):
    """A round prize in cents; on average RTP% of the case cost, big prizes rare."""
    rows = case_table(cfg)
    require(rows, "Кейс ещё не настроен")
    u = secrets.randbelow(10**9) / 10**9 if roll is None else roll
    for v, p in rows:
        if u < p:
            return v
        u -= p
    return rows[-1][0]


def cashcase_odds(cfg):
    """What the money case can drop and how often, for the viewer to see."""
    try:
        rows = case_table(cfg)
    except TypeError:
        return []
    if not rows:
        return []
    chances = bonus_chances(cfg)
    bonus = min(100, sum(chances.values())) / 100
    out = [
        {"label": f"Бонуска {n:,} ₽".replace(",", " "), "chance": round(c, 2), "cents": 0, "bonus": n}
        for n, c in reversed(chances.items())
        if c
    ]
    for v, p in reversed(rows):
        out.append({"label": f"{v / 100:g} USDT", "chance": round((1 - bonus) * p * 100, 2), "cents": v})
    return out


def order_name(kind, detail):
    if kind == "tgprem":
        return f"Telegram Premium на {detail} мес."
    if kind == "prefix":
        return f"Префикс в чате ТГ: «{detail}»"
    if kind == "unban":
        return "Разбан в чате " + UNBAN_WHERE.get(detail, detail)
    if kind == "bonus":
        return f"Бонуска {detail} ₽"
    if kind == "donate":
        return "Донат на стрим"
    return PRODUCTS.get(kind, kind)


def bonus_price(cfg, nominal):
    """A bigger bonus costs more: its own price, or the 1 600 ₽ price scaled up."""
    base = cfg.get("bonus_price", 0)
    own = cfg.get(f"bonus{nominal}_price", 0) if nominal != 1600 else 0
    return own or base * nominal // 1600


def product_price(cfg, kind):
    """Price a tile shows: the cheapest variant for Premium."""
    if kind == "tgprem":
        return min((cfg.get(f"tgprem{m}_price", 0) for m in PREMIUM_MONTHS if cfg.get(f"tgprem{m}_price", 0)), default=0)
    return cfg.get(kind + "_price", 0)


def product_on(cfg, kind):
    if not product_price(cfg, kind):
        return False
    if kind in MANUAL or kind == "donate":
        return True
    if kind == "cashcase":
        return flag(kind) and bool(cashcase_odds(cfg))
    if kind in ("tgcase", "depcase"):
        import loot

        return bool(loot.table(cfg, kind))
    return flag(kind)


def take_order(q, uid, kind, request_key, nominal=None, address=None, option=None):
    require(kind in PRODUCTS)
    require(
        re.fullmatch(r"[A-Za-z0-9-]{8,80}", str(request_key)), "Неверный ключ запроса"
    )
    key = f"{uid}:{request_key}"
    old = q("SELECT id FROM cases WHERE request_key=?", (key,)).fetchone()
    if old:
        return old[0]
    cfg = settings(q)
    price = cfg.get(kind + "_price", 0)
    require(kind not in ("tgcase", "depcase"), "Кейс открывается отдельно")
    require(product_on(cfg, kind), "Сейчас недоступно")
    detail = ""
    if kind == "tgprem":
        require(nominal in PREMIUM_MONTHS and cfg.get(f"tgprem{nominal}_price", 0), "Выберите срок")
        price, detail = cfg[f"tgprem{nominal}_price"], str(nominal)
    elif kind == "prefix":
        detail = str(option or "").strip()
        require(1 <= len(detail) <= 16 and "\n" not in detail, "Префикс: от 1 до 16 символов")
    elif kind == "unban":
        require(option in UNBAN_WHERE, "Выберите, где разбанить")
        detail = option
    elif kind == "donate":
        # The price field is the minimum; the viewer chooses how much to give.
        require(type(nominal) is int and price <= nominal <= 10**7, f"Донат от {price} монет")
        price = nominal
        detail = " ".join(str(option or "").split())
        require(1 <= len(detail) <= 150, "Сообщение: от 1 до 150 символов")
    if kind == "stars":
        detail = str(integer(cfg.get("stars_coins"), 1))
    elif kind == "usdt":
        detail = str(integer(cfg.get("usdt_cents"), 1))
    elif kind == "bonus":
        require(nominal in (1600, 3200, 4800), "Выберите номинал")
        detail = str(nominal)
        price = bonus_price(cfg, nominal)
    elif kind == "cashcase":
        detail = str(cashcase_prize(cfg))
    if kind != "stars":
        require(balance(q, uid)[0] >= price, "Недостаточно монет")
    cid = token()
    q(
        "INSERT INTO cases(id,tg,kind,title,status,created,price,detail,request_key,wallet) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (cid, uid, kind, order_name(kind, detail) if kind in MANUAL else PRODUCTS[kind], "waiting", now(),
         price, detail, key, ""),
    )
    if kind != "stars":
        entry(q, "reserve:" + cid, uid, -price, price, PRODUCTS[kind], "В резерве", cid)
    if kind == "cashcase":
        roll, nominal = secrets.randbelow(10000), None
        for n, c in bonus_chances(cfg).items():
            if roll < c * 100:
                nominal = n
                break
            roll -= c * 100
        if nominal:
            # The prize is the right to a bonus on stream, handled like a bought one.
            name = f"{nominal:,} ₽".replace(",", " ")
            won = token()
            q(
                "INSERT INTO cases(id,tg,kind,title,status,created,price,detail) VALUES(?,?,?,?,?,?,?,?)",
                (won, uid, "bonus", PRODUCTS["bonus"] + " · из кейса", "waiting", now(), 0, str(nominal)),
            )
            notify_mods(
                q,
                "order:" + won,
                f"Заявка {won} · Бонуска {name} из кейса\nПолучатель {who(q, uid)} (ID {uid})",
                won,
            )
            q("UPDATE cases SET detail=? WHERE id=?", (f"bonus{nominal}", cid))
            settle(q, get_case(q, cid), True, f"Выпала бонуска {name} · заявка " + won)
        else:
            # The win is fixed now; moderators contact the viewer and pay where they ask.
            notify_mods(
                q,
                "order:" + cid,
                f"Заявка {cid} · Денежный кейс · выигрыш {int(detail) / 100:.2f} USDT\n"
                f"Победитель {who(q, uid)} (ID {uid}) — свяжитесь и выдайте приз",
                cid,
            )
    if kind == "donate":
        if cfg.get("donate_auto"):
            import donate

            settle(q, get_case(q, cid), True, "Показан на стриме")
            donate.enqueue(q, get_case(q, cid))
        else:
            notify_mods(
                q,
                "order:" + cid,
                f"Донат {price} монет от {who(q, uid)}: «{detail}»\nОдобрите в приложении, чтобы показать на стриме",
                cid,
            )
    if kind in ("bonus", "usdt", *MANUAL):
        notify_mods(
            q,
            "order:" + cid,
            f"Заявка {cid} · {order_name(kind, detail)}\nПолучатель {who(q, uid)} (ID {uid})",
            cid,
        )
    return cid


def settle(q, c, success, reason):
    cid = c["id"]
    status = "done" if success else "cancelled"
    changed = q(
        "UPDATE cases SET status=?,reason=? WHERE id=? AND status IN ('waiting','working','inventory')",
        (status, reason, cid),
    ).rowcount
    require(changed, "Статус уже изменился")
    entry(
        q,
        "settle:" + cid,
        c["tg"],
        0 if success else c["price"],
        -c["price"],
        c["title"],
        "Списано из резерва" if success else "Резерв возвращён",
        cid,
    )
    notify(q, "settle:" + cid, c["tg"], f"{c['title']} · {reason}", cid)


def add_message(q, uid, cid, body, image="", key=None):
    c = visible(q, uid, cid)
    tech = support(uid)
    authorize(c["tg"] == uid or tech)
    require(body or image, "Введите сообщение")
    require(len(body) <= 3000)
    mid = key or token()
    if not q(
        "INSERT INTO messages VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
        (mid, cid, uid, body, image, now()),
    ).rowcount:
        return
    q("INSERT INTO tickets VALUES(?,0) ON CONFLICT(ref) DO UPDATE SET closed=0", (cid,))
    other = c["tg"] if tech else os.getenv("TECH_ID")
    notify(
        q,
        "support:" + mid,
        other,
        f"Обращение {cid}\n" + (body or "Скриншот в карточке"),
        cid,
    )
