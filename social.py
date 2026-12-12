"""Achievements, per-type notification settings and broadcasts (news, new tasks, new goods)."""

import economy as e

# Notification types a viewer can switch off. The stream start is not here: it always comes.
TYPES = {
    "tasks": "Новые задания",
    "products": "Новые товары",
    "giveaways": "Розыгрыши",
    "cases": "Ежедневный кейс готов",
    "coins": "Монеты за эфир",
    "chat": "Напоминание написать в чат",
    "orders": "Статус заказа",
    "friends": "Новый друг",
    "news": "Новости",
}
PREFIX = {
    "task-new:": "tasks",
    "product-new:": "products",
    "gw-new:": "giveaways",
    "daily-ready:": "cases",
    "coins:": "coins",
    "chat-remind:": "chat",
    "settle:": "orders",
    "result:": "orders",
    "deposit-result:": "orders",
    "friend-new:": "friends",
    "news:": "news",
}

ACHIEVEMENTS = [
    # id, title, target, reward, unit
    ("hours", "100 часов на эфирах", 100, 5000, "ч"),
    ("messages", "1000 сообщений в чате", 1000, 3000, ""),
    ("friends", "10 друзей", 10, 4000, ""),
    ("earned", "100 000 монет заработано", 100000, 5000, ""),
]


def category(key):
    return next((t for p, t in PREFIX.items() if key.startswith(p)), None)


def muted(q, uid):
    row = q("SELECT mute FROM members WHERE tg=?", (uid,)).fetchone()
    return set(filter(None, (row[0] if row else "").split(",")))


def set_mute(q, uid, kind, on):
    e.require(kind in TYPES)
    now = muted(q, uid)
    now.discard(kind) if on else now.add(kind)
    q("UPDATE members SET mute=? WHERE tg=?", (",".join(sorted(now)), uid))


def allowed(q, key, uid):
    kind = category(key)
    return not kind or kind not in muted(q, uid)


def broadcast(q, base, body, ref=""):
    """One notice per viewer; muting is checked at delivery."""
    for (uid,) in q("SELECT tg FROM members WHERE banned=''").fetchall():
        e.notify(q, f"{base}:{uid}", uid, body, ref)


def progress(q, uid):
    # Watch time: 10-minute windows of a stream in which the viewer wrote in chat (one ledger row each).
    minutes = 10 * q("SELECT COUNT(*) FROM ledger WHERE tg=? AND key LIKE ?", (uid, "chat:%")).fetchone()[0]
    return {
        "hours": minutes // 60,
        "messages": q("SELECT chat_msgs FROM members WHERE tg=?", (uid,)).fetchone()[0],
        "friends": q("SELECT COUNT(*) FROM members WHERE inviter=? AND qualified=1", (uid,)).fetchone()[0],
        "earned": e.earned(q, uid),
    }


def achievements(q, uid):
    have = progress(q, uid)
    out = []
    for aid, title, target, reward, unit in ACHIEVEMENTS:
        claimed = bool(q("SELECT 1 FROM ledger WHERE key=?", (f"ach:{aid}:{uid}",)).fetchone())
        out.append(dict(id=aid, title=title, target=target, reward=reward, unit=unit,
                        have=min(have[aid], target), claimed=claimed))
    return out


def claim(q, uid, aid):
    a = next((x for x in achievements(q, uid) if x["id"] == aid), None)
    e.require(a, "Нет такого достижения")
    e.require(not a["claimed"], "Награда уже получена")
    e.require(a["have"] >= a["target"], "Достижение ещё не выполнено")
    e.require(not e.banned(q, uid), "Аккаунт заблокирован")
    e.entry(q, f"ach:{aid}:{uid}", uid, a["reward"], 0, "Достижение: " + a["title"])


def reminders(q):
    """Daily case ready again, and a nudge to write in chat during a stream."""
    now = e.now()
    for uid, last in q(
        "SELECT tg, MAX(created) FROM cases WHERE kind='daily' GROUP BY tg HAVING MAX(created)<=? AND MAX(created)>?",
        (now - 86400, now - 3 * 86400),
    ).fetchall():
        e.notify(q, f"daily-ready:{uid}:{last}", uid, "🎁 Ежедневный кейс снова доступен — откройте его бесплатно в приложении")
    for channel, started, slug in q(
        "SELECT s.channel,s.started,c.slug FROM streams s JOIN channels c ON c.id=s.channel "
        "WHERE s.ended IS NULL AND s.started<=? AND s.started>? AND c.enabled=1",
        (now - 15 * 60, now - 3 * 3600),
    ).fetchall():
        for (uid,) in q(
            "SELECT l.tg FROM links l JOIN members m ON m.tg=l.tg WHERE m.banned='' AND NOT EXISTS "
            "(SELECT 1 FROM ledger g WHERE g.tg=l.tg AND g.key LIKE ?)",
            (f"chat:{channel}:{started}:%",),
        ).fetchall():
            e.notify(
                q,
                f"chat-remind:{channel}:{started}:{uid}",
                uid,
                f"💬 {slug} в эфире, а вы ещё не писали в чат — монеты идут каждые 10 минут, в которые вы писали",
            )


def stream_coins(q, channel, started):
    """After a stream: tell each viewer how many coins the chat brought."""
    for uid, total in q(
        "SELECT tg, SUM(amount) FROM ledger WHERE key LIKE ? GROUP BY tg",
        (f"chat:{channel}:{started}:%",),
    ).fetchall():
        if total:
            e.notify(q, f"coins:{channel}:{started}:{uid}", uid, f"🪙 За эфир начислено {total} {e.coins_word(total)} — спасибо, что были в чате!")
