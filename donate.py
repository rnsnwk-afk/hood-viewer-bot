"""Donations for coins: a viewer pays coins with a message, a moderator approves it,
and the stream overlay (an OBS browser source) pops it up."""

import hmac
import json
import secrets

import economy as e
from storage import lock_row


def enqueue(q, c):
    """An approved donation joins the overlay queue once."""
    row = q("SELECT username FROM members WHERE tg=?", (c["tg"],)).fetchone()
    name = "@" + row[0] if row and row[0] else "Зритель"
    q(
        "INSERT INTO donations(id,name,amount,message,created) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",
        (c["id"], name, c["price"], c["detail"], e.now()),
    )


def approve(q, uid, cid):
    e.authorize(e.moderator(uid))
    c = e.get_case(q, cid)
    e.require(c["kind"] == "donate" and c["status"] in ("waiting", "working"), "Донат уже обработан")
    e.settle(q, c, True, "Показан на стриме")
    enqueue(q, c)
    e.note(q, uid, "donate ok", cid)


def overlay_key(q, uid, fresh=False):
    """The secret in the overlay link; a fresh one invalidates the old link."""
    e.authorize(e.role(uid) == "hood")
    key = e.settings(q).get("overlay_key", "")
    if fresh or not key:
        key = secrets.token_urlsafe(18)
        q(
            "INSERT INTO settings VALUES('overlay_key',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
            (json.dumps(key),),
        )
    return key


def test(q, uid):
    e.authorize(e.moderator(uid))
    q(
        "INSERT INTO donations(id,name,amount,message,created) VALUES(?,?,?,?,?)",
        ("test-" + e.token(), "@hood_test", 1000, "Проверка оверлея: так будет выглядеть донат", e.now()),
    )


def next_for_overlay(q, key):
    """The oldest unshown donation for a valid overlay key, marked as shown."""
    real = e.settings(q).get("overlay_key", "")
    if not real or not hmac.compare_digest(str(key).encode(), real.encode()):
        return None
    row = q(
        "SELECT id,name,amount,message FROM donations WHERE shown IS NULL ORDER BY created LIMIT 1" + lock_row()
    ).fetchone()
    if not row:
        return {}
    q("UPDATE donations SET shown=? WHERE id=?", (e.now(), row[0]))
    voice = e.settings(q).get("donate_voice", 1)
    return {"name": row[1], "amount": row[2], "message": row[3], "voice": bool(voice)}
