import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import main


class Response:
    def __init__(self, body):
        self.body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def raise_for_status(self):
        pass

    async def json(self):
        return self.body


class Kick:
    def post(self, url, data):
        assert data["code"] == "example" and data["code_verifier"]
        return Response({"access_token": "test"})

    def get(self, url, headers):
        assert headers == {"Authorization": "Bearer test"}
        return Response({"data": [{"user_id": 25, "name": "streamer"}]})


class LinkTest(unittest.IsolatedAsyncioTestCase):
    async def test_round_trip(self):
        with (
            patch.dict(os.environ, {"DATABASE_URL": "", "VERCEL": ""}),
            tempfile.TemporaryDirectory() as folder,
            patch.multiple(
                main,
                DB=str(Path(folder) / "db"),
                BOT="bot",
                CLIENT="client",
                SECRET="secret",
                BASE="https://example.org",
            ),
        ):
            main.setup()
            app = web.Application()
            app["bot_name"] = "test_bot"
            app["http"] = Kick()
            app.router.add_post("/start", main.start)
            app.router.add_post("/status", main.status)
            app.router.add_get("/callback", main.callback)
            async with TestClient(TestServer(app)) as client:
                self.assertEqual((await client.post("/start")).status, 401)
                data = dict(
                    auth_date=str(int(time.time())), user=json.dumps({"id": 100})
                )
                signed = "\n".join(f"{k}={v}" for k, v in sorted(data.items())).encode()
                data["hash"] = hmac.new(
                    hmac.digest(b"WebAppData", b"bot", "sha256"), signed, hashlib.sha256
                ).hexdigest()
                headers = {"X-Telegram-Init-Data": urlencode(data)}
                response = await client.post("/start", headers=headers)
                query = parse_qs(urlsplit((await response.json())["url"]).query)
                params = {"code": "example", "state": query["state"][0]}
                page = await (await client.get("/callback", params=params)).text()
                receipt = page.split("?start=k_")[1].split('"')[0]
                self.assertIn("другом", main.finish(101, receipt))
                self.assertIn("подключён", main.finish(100, receipt))
                self.assertIn("устарела", main.finish(100, receipt))
                self.assertEqual(
                    await (await client.post("/status", headers=headers)).json(),
                    {"name": "streamer"},
                )
                self.assertNotIn(
                    "?start=k_",
                    await (await client.get("/callback", params=params)).text(),
                )
