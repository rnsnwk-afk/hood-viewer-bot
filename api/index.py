"""Vercel WSGI entry point. Share the OAuth handlers with the local bot."""

import asyncio
import hmac
import json
import os
from functools import lru_cache
from types import SimpleNamespace
from urllib.parse import parse_qsl

from aiohttp import ClientSession, ClientTimeout, web

import economy
import kick_events
import main
import viewer


@lru_cache(maxsize=1)
def prepare_database():
    main.setup()


def reward_webhook(env):
    size = int(env.get("CONTENT_LENGTH") or 0)
    if size < 0 or size > 65536:
        return web.Response(status=413)
    body = env["wsgi.input"].read(size)
    headers = {
        name: env.get("HTTP_" + name.replace("-", "_").upper(), "")
        for name in (
            "Kick-Event-Message-Id",
            "Kick-Event-Message-Timestamp",
            "Kick-Event-Signature",
            "Kick-Event-Type",
            "Kick-Event-Version",
        )
    }
    if not kick_events.verify(headers, body):
        raise web.HTTPUnauthorized()
    if (
        headers["Kick-Event-Type"] in economy.EVENTS
        and headers["Kick-Event-Version"] == "1"
    ):
        prepare_database()
        try:
            kick_events.record(
                main.DB,
                json.loads(body),
                headers["Kick-Event-Type"],
                headers["Kick-Event-Message-Timestamp"],
            )
            if headers["Kick-Event-Type"] == kick_events.EVENT:
                kick_events.capture(main.DB, headers, body)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise web.HTTPBadRequest()
    return web.Response(status=204)


async def jobs_endpoint(request):
    import jobs

    key = os.getenv("JOBS_SECRET", "")
    if not key or not hmac.compare_digest(
        request.headers.get("Authorization", ""), "Bearer " + key
    ):
        raise web.HTTPForbidden()
    data = await request.json()
    # Queue delivery and payouts must not depend on the Kick API being healthy.
    result = await jobs.tick(request.app["http"])
    if data.get("sync"):
        try:
            await jobs.sync_channels(request.app["http"])
            result["sync"] = "ok"
        except Exception as ex:
            print("sync:", type(ex).__name__, ex, flush=True)
            result["sync"] = type(ex).__name__
    return web.json_response(result)


async def dispatch(env):
    path = env["PATH_INFO"]
    routes = {
        "/api/app": ("POST", viewer.endpoint),
        "/api/partner": ("POST", viewer.partner),
        "/api/jobs": ("POST", jobs_endpoint),
        "/api/status": ("POST", main.status),
        "/api/clientlog": ("POST", main.clientlog),
        "/api/overlay": ("POST", main.overlay),
        "/api/kick/connect": ("POST", main.start),
        "/oauth/kick/callback": ("GET", main.callback),
        "/api/kick/events": ("POST", reward_webhook),
        "/api/telegram": ("POST", None),
    }
    if path == "/api/index":
        path = dict(parse_qsl(env.get("QUERY_STRING", ""))).get("route")
    if path not in routes:
        raise web.HTTPNotFound()
    method, handler = routes[path]
    if env["REQUEST_METHOD"] != method:
        raise web.HTTPMethodNotAllowed(env["REQUEST_METHOD"], [method])
    if handler is reward_webhook:
        response = reward_webhook(env)
        if env.get("HTTP_KICK_EVENT_TYPE") == "livestream.status.updated":
            async with ClientSession(timeout=ClientTimeout(total=8)) as http:
                import jobs

                await jobs.tick(http)
        return response
    headers = {
        "X-Telegram-Init-Data": env.get("HTTP_X_TELEGRAM_INIT_DATA", ""),
        "User-Agent": env.get("HTTP_USER_AGENT", ""),
    }
    request = SimpleNamespace(
        headers=headers, query=dict(parse_qsl(env.get("QUERY_STRING", "")))
    )
    if handler in (main.status, main.start, viewer.endpoint):
        main.identity(request)
    if handler is None:
        secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
        if not secret or not hmac.compare_digest(
            secret.encode(),
            env.get("HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN", "").encode(),
        ):
            raise web.HTTPForbidden()
    if not os.getenv("DATABASE_URL") or not os.getenv("BOT_USERNAME"):
        raise web.HTTPServiceUnavailable(text="Подключение ещё не настроено.")
    prepare_database()
    size = int(env.get("CONTENT_LENGTH") or 0)
    if not 0 <= size <= 2500000:
        return web.Response(status=413)
    body = env["wsgi.input"].read(size) if size else b"{}"

    async def read_json():
        try:
            return json.loads(body)
        except ValueError:
            raise web.HTTPBadRequest(text="Ошибка JSON")

    request.json = read_json
    request.headers["Authorization"] = env.get("HTTP_AUTHORIZATION", "")
    async with ClientSession(timeout=ClientTimeout(total=15)) as http:
        request.app = {"http": http, "bot_name": await main.bot_name(http)}
        if handler:
            return await handler(request)
        await main.safe_update(http, await request.json())
        return web.Response(text="ok")


def app(environ, start_response):
    try:
        response = asyncio.run(dispatch(environ))
    except web.HTTPException as error:
        response = error
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        }
    )
    start_response(
        f"{response.status} {response.reason}", list(response.headers.items())
    )
    return [response.body or b""]
