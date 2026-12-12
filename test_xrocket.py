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
            if oid == "test" and created.count("test") == 1:
                await asyncio.sleep(1.0)        # first attempt: answer later than the client waits
            return web.json_response(stored[oid], status=201)

        app = web.Application()
        app.router.add_get("/api/v1/payout", get)
        app.router.add_post("/api/v1/payouts", post)
        self.enterContext(patch.dict(os.environ, {"XROCKET_TOKEN": "demo"}))
        async with TestServer(app) as server:
            base = str(server.make_url("")).rstrip("/")
            c = {"id": "test", "detail": "25", "tg": 1}
            # Only the first call needs a short timeout; the retries must not race the clock on slow machines.
            async with ClientSession(timeout=ClientTimeout(total=0.3)) as fast:
                with self.assertRaises(TimeoutError):
                    await payout_status(fast, c, base)
            http = ClientSession(timeout=ClientTimeout(total=10))
            self.addAsyncCleanup(http.close)
            self.assertEqual(await payout_status(http, c, base), "finished")
            self.assertEqual(
                await payout_status(http, dict(c, id="bad"), base), "failed"
            )
            self.assertEqual(created, ["test", "bad"])
