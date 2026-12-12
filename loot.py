"""Item cases (the Telegram case, the free daily case) and promo codes that open them.

A case table is plain text Hood edits in the admin, one prize per line:
"500 баллов | 30". Coin prizes are credited at once; anything else
(Stars, Premium, a gift) waits for a moderator like a shop order.
"""

import re
import secrets

import economy as e
from storage import lock_row

TITLES = {"daily": "Ежедневный кейс", "tgcase": "Кейс Телеграма", "depcase": "Кейс к депозиту", "promocase": "Промо-кейс"}
# Opened only with a promo code, never sold or free.
PROMO_ONLY = ("promocase",)
# Paid cases: the price is "<kind>_price" in the admin; 0 hides the case.
PAID = ("tgcase", "depcase")
DAY = 24 * 3600
DEFAULTS = {
    "daily": "\n".join(
        [
            "50 монет | 40",
            "100 монет | 25",
            "150 монет | 15",
            "200 монет | 10",
            "300 монет | 6",
            "500 монет | 3",
            "700 монет | 0.9",
            "1000 монет | 0.1",
        ]
    ),
    "tgcase": "\n".join(
        [
            "250 монет | 45",
            "500 монет | 30",
            "100 Telegram Stars | 15",
            "500 Telegram Stars | 5",
            "Telegram Premium 1 мес. | 3",
            "Telegram Premium 3 мес. | 1.5",
            "Мишка с росписью | 0.5",
        ]
    ),
    # Hood's deposit bonus: the prize is a percentage added to the viewer's next deposit.
    "depcase": "\n".join(
        [
            "+20% к депозиту | 30",
            "+30% к депозиту | 22",
            "+40% к депозиту | 16",
            "+50% к депозиту | 12",
            "+60% к депозиту | 8",
            "+70% к депозиту | 5",
            "+80% к депозиту | 3.5",
            "+90% к депозиту | 2",
            "+100% к депозиту | 1.5",
        ]
    ),
    # Mass promo (≈1500 opens): mostly coins, real prizes very rare.
    "promocase": "\n".join(
        [
            "300 монет | 55",
            "500 монет | 28",
            "700 монет | 10",
            "1000 монет | 6",
            "+20% к депозиту | 0.5",
            "2 USDT | 0.25",
            "5 USDT | 0.1",
            "Бонуска 1 600 ₽ | 0.1",
            "Мишка в Telegram | 0.05",
        ]
    ),
}
INVENTORY_NOTE = "Приз лежит в инвентаре: Профиль → Инвентарь. Выведите его, когда захотите."
COINS = re.compile(r"^(\d[\d ]*)\s*(монет[аы]?|балл(?:ов|а)?)$", re.I)


def parse(raw):
    """Lines "label | chance" -> [(label, weight)]; raises on junk."""
    out = []
    for line in str(raw or "").splitlines():
        if not line.strip():
            continue
        label, sep, chance = line.rpartition("|")
        label = label.strip()
        e.require(sep and label and len(label) <= 40, "Строка приза: «Название | шанс», например «500 монет | 30»")
        try:
            weight = float(chance.strip().replace(",", "."))
        except ValueError:
            weight = -1
        e.require(0 < weight <= 100, f"Шанс у «{label}»: число больше 0")
        out.append((label, weight))
    e.require(len(out) <= 30, "Призов: не больше 30")
    return out


def coins(label):
    m = COINS.match(label.strip())
    return int(m.group(1).replace(" ", "")) if m else 0


def table(cfg, kind):
    rows = parse(cfg.get(kind + "_items", DEFAULTS[kind]))
    total = sum(w for _, w in rows)
    return [
        {"label": label, "chance": round(w * 100 / total, 2), "coins": coins(label), "i": i}
        for i, (label, w) in enumerate(rows)
    ]


def daily_left(q, uid):
    """Seconds until the next free daily case; 0 when it can be opened."""
    last = q("SELECT MAX(created) FROM cases WHERE tg=? AND kind='daily'", (uid,)).fetchone()[0]
    return max(0, last + DAY - e.now()) if last else 0


def wait_text(left):
    h, m = left // 3600, left % 3600 // 60
    return f"{h} ч {m} мин" if h else f"{max(1, m)} мин"


def open_case(q, uid, kind, request_key, via=""):
    """Draw a prize; returns (case id, prize index). via: promo code for a free open."""
    e.require(kind in TITLES)
    e.require(re.fullmatch(r"[A-Za-z0-9-]{8,80}", str(request_key)), "Неверный ключ запроса")
    key = f"{uid}:{request_key}"
    cfg = e.settings(q)
    rows = table(cfg, kind)
    old = q("SELECT id,detail FROM cases WHERE request_key=?", (key,)).fetchone()
    if old:
        return old[0], next((r["i"] for r in rows if r["label"] == old[1]), 0)
    e.require(rows, "Кейс ещё не настроен")
    e.require(not e.banned(q, uid), "Аккаунт заблокирован")
    e.member(q, uid)
    q("SELECT tg FROM members WHERE tg=?" + lock_row(), (uid,)).fetchone()
    price = 0
    e.require(via or kind not in PROMO_ONLY, "Этот кейс открывается только по промокоду")
    if kind == "daily" and not via:
        # Free coins invite twinks: one Kick account, one daily case.
        e.require(q("SELECT 1 FROM links WHERE tg=?", (uid,)).fetchone(), "Сначала подключите Kick")
        left = daily_left(q, uid)
        e.require(not left, "Следующий ежедневный кейс через " + wait_text(left))
    elif kind in PAID and not via:
        price = cfg.get(kind + "_price", 0)
        e.require(price, "Сейчас недоступно")
        e.require(e.balance(q, uid)[0] >= price, "Недостаточно монет")
    u = secrets.randbelow(10**6) / 10**6 * sum(r["chance"] for r in rows)
    won = rows[-1]
    for r in rows:
        if u < r["chance"]:
            won = r
            break
        u -= r["chance"]
    title = TITLES[kind] + (" · промокод" if via and kind not in PROMO_ONLY else "")
    cid = e.token()
    q(
        # A promo open is its own kind so it never counts against the daily timer; period keeps the table.
        "INSERT INTO cases(id,tg,kind,title,status,created,price,detail,request_key,wallet,period) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (cid, uid, "promo" if via else kind, title, "waiting", e.now(), price, won["label"], key, "", kind),
    )
    if price:
        e.entry(q, "reserve:" + cid, uid, -price, price, title, "В резерве", cid)
    if won["coins"]:
        e.entry(q, "loot:" + cid, uid, won["coins"], 0, f"{title}: {won['label']}", "Зачислено", cid)
        if price:
            e.settle(q, e.get_case(q, cid), True, "Выпало: " + won["label"])
        else:
            q("UPDATE cases SET status='done',reason=? WHERE id=?", ("Выпало: " + won["label"], cid))
    else:
        # Gifts wait in the viewer's inventory until they ask for them.
        q("UPDATE cases SET status='inventory' WHERE id=?", (cid,))
        e.notify(
            q,
            "inventory:" + cid,
            uid,
            f"🎁 {title}: выпало «{won['label']}»!\n💼 Зайдите в свой инвентарь, чтобы вывести приз: Профиль → Инвентарь.",
            cid,
        )
    return cid, won["i"]


def use_item(q, uid, cid):
    """The viewer takes a prize out of the inventory: it becomes an order for moderators."""
    c = e.get_case(q, cid)
    e.authorize(c["tg"] == uid)
    e.require(not e.banned(q, uid), "Аккаунт заблокирован")
    e.require(
        q("UPDATE cases SET status='waiting' WHERE id=? AND status='inventory'", (cid,)).rowcount,
        "Приз уже выводится",
    )
    e.notify_mods(
        q,
        "order:" + cid,
        f"Заявка {cid} · {c['title']} · вывод из инвентаря «{c['detail']}»\n"
        f"Получатель {e.who(q, uid)} (ID {uid}) — свяжитесь и выдайте приз",
        cid,
    )
    e.note(q, uid, "use_item", cid)


def promo_create(q, uid, d):
    """One code, or a batch: with count > 1 the code is a prefix and each gets a random tail."""
    e.authorize(e.moderator(uid))
    count = d.get("count") or 1
    e.require(type(count) is int and 1 <= count <= 1000, "Кодов за раз: от 1 до 1000")
    base = str(d.get("code", "")).strip().upper()
    e.require(not base or re.fullmatch(r"[A-Z0-9_-]{3,24}", base), "Промокод: латиница и цифры, 3–24 символа")
    e.require(count == 1 or len(base) <= 18, "Начало кода для пачки: до 18 символов")
    kind = d.get("kind")
    e.require(kind in TITLES or kind == "coins", "Выберите кейс")
    amount = d.get("amount") or 0
    if kind == "coins":
        e.require(type(amount) is int and 1 <= amount <= 100000, "Монет по промокоду: от 1 до 100 000")
    else:
        amount = 0
    uses = d.get("uses")
    e.require(type(uses) is int and 1 <= uses <= 100000, "Активаций: от 1")
    note = " ".join(str(d.get("note") or "").split())[:60]
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: easy to retype from a screen
    made = []
    for _ in range(count * 20):
        if len(made) == count:
            break
        if count == 1 and base:
            code = base
        else:
            tail = "".join(secrets.choice(alphabet) for _ in range(6 if not base else 5))
            code = (base + tail) if base else tail
        if q(
            "INSERT INTO promos(code,kind,uses,used,created,creator,note,amount) VALUES(?,?,?,0,?,?,?,?) ON CONFLICT DO NOTHING",
            (code, kind, uses, e.now(), uid, note, amount),
        ).rowcount:
            made.append(code)
        else:
            e.require(not (count == 1 and base), "Такой промокод уже есть")
    e.note(q, uid, "promo", ",".join(made)[:500])
    return made[0] if count == 1 else made


def promo_delete(q, uid, code):
    e.authorize(e.moderator(uid))
    q("DELETE FROM promos WHERE code=?", (code,))
    e.note(q, uid, "promo delete", code)


def promo_list(q):
    return e.rows(q, "SELECT code,kind,uses,used,created,note,amount FROM promos ORDER BY created DESC, code LIMIT 2000")


def redeem(q, uid, code, request_key):
    code = str(code or "").strip().upper()
    e.require(code, "Введите промокод")
    key = f"{uid}:{request_key}"
    done = q("SELECT period FROM cases WHERE request_key=?", (key,)).fetchone()
    if done:
        return done[0], open_case(q, uid, done[0], request_key, via=code)
    paid = q("SELECT amount FROM ledger WHERE key=?", (f"promo:{code}:{uid}",)).fetchone()
    if paid:  # a retry of a coin code that already went through
        return "coins", (None, paid[0])
    e.require(not e.banned(q, uid), "Аккаунт заблокирован")
    e.require(q("SELECT 1 FROM links WHERE tg=?", (uid,)).fetchone(), "Сначала подключите Kick")
    row = q("SELECT kind,uses,used,amount FROM promos WHERE code=?" + lock_row(), (code,)).fetchone()
    e.require(row, "Промокод не найден")
    kind, uses, used, amount = row
    e.require(used < uses, "Промокод уже закончился — в следующий раз успейте раньше")
    e.require(
        q("INSERT INTO promo_uses VALUES(?,?,?) ON CONFLICT DO NOTHING", (code, uid, e.now())).rowcount,
        "Вы уже активировали этот промокод",
    )
    q("UPDATE promos SET used=used+1 WHERE code=?", (code,))
    if kind == "coins":
        e.entry(q, f"promo:{code}:{uid}", uid, amount, 0, f"Промокод {code}", "Зачислено")
        return "coins", (None, amount)
    return kind, open_case(q, uid, kind, request_key, via=code)
