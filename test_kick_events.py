import base64
import io
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

import kick_events
import main
from api.index import prepare_database, reward_webhook


class KickEventsTest(unittest.TestCase):
    def test_signed_delivery_and_repeat(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        event = dict(
            id="exchange",
            status="accepted",
            redeemed_at="2026-11-28T12:00:00Z",
            broadcaster={"user_id": kick_events.HOOD_KICK_ID},
            redeemer={"user_id": 42},
            reward={"title": "Монеты в приложении", "cost": 150, "id": "reward"},
        )

        def deliver(data, tamper=False):
            body = json.dumps(data).encode()
            signature = key.sign(b"msg.ts." + body, padding.PKCS1v15(), hashes.SHA256())
            if tamper:
                body += b" "
            return reward_webhook(
                {
                    "HTTP_KICK_EVENT_MESSAGE_ID": "msg",
                    "HTTP_KICK_EVENT_MESSAGE_TIMESTAMP": "ts",
                    "HTTP_KICK_EVENT_SIGNATURE": base64.b64encode(signature).decode(),
                    "HTTP_KICK_EVENT_TYPE": kick_events.EVENT,
                    "HTTP_KICK_EVENT_VERSION": "1",
                    "wsgi.input": io.BytesIO(body),
                    "CONTENT_LENGTH": str(len(body)),
                }
            )

        with (
            patch.dict(os.environ, {"DATABASE_URL": "", "VERCEL": ""}),
            tempfile.TemporaryDirectory() as tmp,
            patch.object(main, "DB", tmp + "/db"),
            patch.object(kick_events, "public_key", return_value=key.public_key()),
        ):
            prepare_database.cache_clear()
            prepare_database()
            with sqlite3.connect(main.DB) as db:
                db.execute("INSERT INTO links VALUES(1,42,'viewer')")
            for update in [
                dict(event, id="pending", status="pending"),
                dict(event, id="other", broadcaster={"user_id": 1}),
                event,
                event,
            ]:
                self.assertEqual(deliver(update).status, 204)
            with self.assertRaises(web.HTTPUnauthorized):
                deliver(event, tamper=True)
            with sqlite3.connect(main.DB) as db:
                self.assertEqual(
                    db.execute(
                        "SELECT redemption_id,telegram_id FROM kick_redemptions"
                    ).fetchall(),
                    [("exchange", 1)],
                )
            prepare_database.cache_clear()
