import base64
import binascii
import json
import time
from datetime import datetime
from functools import lru_cache
from urllib.request import Request, urlopen

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

import economy as e
from storage import transaction

EVENT = "channel.reward.redemption.updated"
CHAT_WINDOW = 600  # seconds: chat pays once per 10 minutes of a stream
HOOD_KICK_ID = 67350895
KEY_URL = "https://api.kick.com/public/v1/public-key"


@lru_cache(maxsize=1)
def public_key(hour):
    # Kick's CDN answers 403 to the default Python-urllib agent.
    req = Request(KEY_URL, headers={"User-Agent": "HoodApp/1.0", "Accept": "application/json"})
    with urlopen(req, timeout=6) as response:
        pem = json.load(response)["data"]["public_key"]
    return serialization.load_pem_public_key(pem.encode())


def verify(headers, body):
    message = headers.get("Kick-Event-Message-Id", "")
    timestamp = headers.get("Kick-Event-Message-Timestamp", "")
    try:
        signature = base64.b64decode(
            headers.get("Kick-Event-Signature", ""), validate=True
        )
        signed = b".".join((message.encode("ascii"), timestamp.encode("ascii"), body))
    except (UnicodeError, binascii.Error):
        return False
    if not (message and timestamp and signature):
        return False
    try:
        public_key(int(time.time() // 3600)).verify(
            signature, signed, padding.PKCS1v15(), hashes.SHA256()
        )
        return True
    except InvalidSignature:
        return False


def stamp(value):
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def seen(db_path, kind, info):
    """Diagnostics: when each Kick event type last arrived, how many, and the last problem."""
    with transaction(db_path, write=True) as q:
        q(
            "INSERT INTO kick_seen VALUES(?,?,1,?) ON CONFLICT(event) DO UPDATE "
            "SET at=excluded.at,count=kick_seen.count+1,info=excluded.info",
            (kind, e.now(), str(info)[:300]),
        )


def record(db_path, event, kind=EVENT, delivery_time=None):
    try:
        _record(db_path, event, kind, delivery_time)
    except Exception as ex:
        seen(db_path, kind + ":error", f"{type(ex).__name__}: {ex}")
        raise
    if kind == "chat.message.sent":
        seen(db_path, kind, (event.get("sender") or {}).get("user_id", ""))


def _record(db_path, event, kind=EVENT, delivery_time=None):
    channel = event["broadcaster"]["user_id"]
    with transaction(db_path, write=True) as q:
        cfg = q(
            "SELECT reward_id,exchange,chat,slug FROM channels WHERE id=? AND enabled=1",
            (channel,),
        ).fetchone()
        if not cfg:
            return
        reward_id, rate, chat, slug = cfg
        if e.paused(q) and kind in ("channel.followed", "chat.message.sent"):
            return
        if kind == "channel.followed":
            q(
                "INSERT INTO follows VALUES(?,?) ON CONFLICT DO NOTHING",
                (channel, event["follower"]["user_id"]),
            )
            if delivery_time:
                day = (
                    datetime.fromtimestamp(stamp(delivery_time), e.MSK)
                    .date()
                    .isoformat()
                )
                q(
                    "INSERT INTO follow_days VALUES(?,?,?) ON CONFLICT DO NOTHING",
                    (channel, event["follower"]["user_id"], day),
                )
        elif kind == "livestream.status.updated":
            started = stamp(event["started_at"])
            ended = None if event["is_live"] else stamp(event["ended_at"])
            created = q(
                "INSERT INTO streams VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
                (channel, started, ended, event.get("title", "")),
            ).rowcount
            if ended is not None:
                q(
                    "UPDATE streams SET ended=? WHERE channel=? AND started=?",
                    (ended, channel, started),
                )
                import social

                social.stream_coins(q, channel, started)
            elif created:
                later = q(
                    "SELECT MIN(started) FROM streams WHERE channel=? AND started>?",
                    (channel, started),
                ).fetchone()[0]
                if later:
                    q(
                        "UPDATE streams SET ended=? WHERE channel=? AND started=?",
                        (later, channel, started),
                    )
                    return
                q(
                    "UPDATE streams SET ended=? WHERE channel=? AND started<? AND ended IS NULL",
                    (started, channel, started),
                )
                for (uid,) in q("SELECT tg FROM members WHERE banned=''").fetchall():
                    e.notify(
                        q,
                        f"live:{channel}:{started}:{uid}",
                        uid,
                        f"🟩 {slug} в эфире на Kick!\n🪙 Заходите и пишите в чат — монеты капают каждые 10 минут\n📱 https://kick.com/{slug}",
                    )
        elif kind == "chat.message.sent" and chat:
            # created_at is not always in the payload; the delivery time is a close substitute.
            at = stamp(event.get("created_at") or delivery_time) if (event.get("created_at") or delivery_time) else e.now()
            stream = q(
                "SELECT started FROM streams WHERE channel=? AND started<=? AND (ended IS NULL OR ended>=?) ORDER BY started DESC LIMIT 1",
                (channel, at, at),
            ).fetchone()
            kick = event["sender"]["user_id"]
            owner = q("SELECT tg FROM links WHERE kick=?", (kick,)).fetchone()
            if stream and owner:
                q("UPDATE members SET chat_msgs=chat_msgs+1 WHERE tg=?", (owner[0],))
                # One reward per 1-minute window of the stream with at least one message.
                # Windows count from the stream start, so midnight never splits one.
                window = (at - stream[0]) // CHAT_WINDOW
                prefix = f"chat:{channel}:{stream[0]}:{window}:"
                uid = owner[0]
                if not q(
                    "SELECT 1 FROM ledger WHERE tg=? AND key LIKE ?",
                    (uid, prefix + "%"),
                ).fetchone():
                    if e.entry(
                        q, prefix + str(kick), uid, chat, 0, "Сообщение в эфире " + slug
                    ):
                        e.qualify(q, uid)
        elif kind == EVENT and event["status"] == "accepted":
            reward = event["reward"]
            if (reward_id and reward["id"] != reward_id) or (
                not reward_id
                and reward["title"].strip().casefold() != "монеты в приложении"
            ):
                return
            rid, kick = event["id"], event["redeemer"]["user_id"]
            if not rid or type(kick) is not int or kick <= 0:
                raise ValueError("Invalid redemption")
            q(
                """INSERT INTO kick_redemptions VALUES(?,?,?,?,?,(SELECT tg FROM links WHERE kick=?))
                 ON CONFLICT DO NOTHING""",
                (rid, reward["id"], kick, reward["cost"], event["redeemed_at"], kick),
            )
            q(
                "INSERT INTO exchange_terms VALUES(?,?,?) ON CONFLICT DO NOTHING",
                (rid, rate, channel),
            )
            owner = q(
                "SELECT telegram_id FROM kick_redemptions WHERE redemption_id=?", (rid,)
            ).fetchone()[0]
            if owner:
                e.member(q, owner)
                e.exchanges(q, owner, kick)


def capture(db_path, headers, body):
    """Keep one signed receipt until the live duplicate-delivery check completes."""
    event = json.loads(body)
    if (
        event.get("status") != "accepted"
        or event["broadcaster"]["user_id"] != HOOD_KICK_ID
    ):
        return
    rid = event["id"]
    with transaction(db_path, write=True) as q:
        if q("SELECT 1 FROM kick_redemptions WHERE redemption_id=?", (rid,)).fetchone():
            q(
                """INSERT INTO exchange_check(slot,redemption,headers,body) VALUES(1,?,?,?)
                 ON CONFLICT DO NOTHING""",
                (rid, json.dumps(headers), base64.b64encode(body).decode()),
            )
