import asyncio
import os
import unittest
from unittest.mock import patch
from aiohttp import ClientSession, ClientTimeout, web
from aiohttp.test_utils import TestServer
from jobs import payout_status


class Transport(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_then_lookup_and_final_rejection(self):
        stored = {}
        created = []

        async def get(r):
            oid = r.query["clientPayoutId"]
            return (
                web.json_response(stored[oid])
                if oid in stored
                else web.json_response({}, status=404)
            )

        async def post(r):
            payload = await r.json()
            self.assertEqual(r.headers["Authorization"], "Bearer demo")
            oid = payload["clientPayoutId"]
            created.append(oid)
            if oid == "bad":
                return web.json_response(
                    {"kind": "validation", "type": "/api/problems/invalid_target"},
                    status=400,
                )
            stored[oid] = dict(payload, status="finished")
            await asyncio.sleep(0.3)
            return web.json_response(stored[oid], status=201)

        app = web.Application()
        app.router.add_get("/api/v1/payout", get)
        app.router.add_post("/api/v1/payouts", post)
        self.enterContext(patch.dict(os.environ, {"XROCKET_TOKEN": "demo"}))
        async with (
            TestServer(app) as server,
            ClientSession(timeout=ClientTimeout(total=0.15)) as http,
        ):
            base = str(server.make_url("")).rstrip("/")
            c = {"id": "test", "detail": "25", "tg": 1}
            with self.assertRaises(TimeoutError):
                await payout_status(http, c, base)
            self.assertEqual(await payout_status(http, c, base), "finished")
            self.assertEqual(
                await payout_status(http, dict(c, id="bad"), base), "failed"
            )
            self.assertEqual(created, ["test", "bad"])
