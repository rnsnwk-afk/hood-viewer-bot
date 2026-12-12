"""Process payable orders and deliver durable bot notifications."""

import asyncio
import base64
import html
import json
import re
import os
import time
from decimal import Decimal

from aiohttp import ClientSession, ClientTimeout, FormData

import economy as e
import kick_events
import main
from storage import transaction


async def payout_status(http, c, base=None):
    base = base or (
        "https://pay.api.testnet.xrocket.exchange"
        if os.getenv("XROCKET_MODE", "testnet") == "testnet"
        else "https://pay.api.xrocket.exchange"
    )
    headers = {"Authorization": "Bearer " + os.environ["XROCKET_TOKEN"]}
    amount = Decimal(c["detail"]) / 100
    # Always reconcile by our immutable ID before creating/retrying a payment.
    async with http.get(
        base + "/api/v1/payout", params={"clientPayoutId": c["id"]}, headers=headers
    ) as r:
        if r.status != 404:
            r.raise_for_status()
            found = await r.json()
            if (
                found.get("clientPayoutId") != c["id"]
                or found.get("asset") != "USDT"
                or Decimal(str(found["amount"])) != amount
            ):
                raise ValueError("Несовпадение реквизитов выплаты")
            return found["status"]
    data = {
        "clientPayoutId": c["id"],
        "target": str(c["tg"]),
        "targetType": "telegram_user_id",
        "amount": str(amount),
        "asset": "USDT",
    }
    async with http.post(base + "/api/v1/payouts", json=data, headers=headers) as r:
        if r.status in (400, 403, 404):
            problem = await r.json()
            if problem.get("type", "").endswith("/payout_client_id_duplicate"):
                return "pending"
            if problem.get("kind") in (
                "client_data_validation",
                "validation",
                "not_found",
                "forbidden",
            ):
                return "failed"
        r.raise_for_status()
        result = await r.json()
        return result.get("status", "pending")


async def payout(http, c, pay=payout_status):
    error = ""
    try:
        status = await pay(http, c)
    except Exception as ex:
        status = "pending"
        error = type(ex).__name__
    with transaction(main.DB, write=True) as q:
        c = e.get_case(q, c["id"])
        # Only orders Hood approved (moved to "working") are paid out.
        if c["status"] != "working":
            return
        if status in ("finished", "failed"):
            e.settle(
                q,
                c,
                status == "finished",
                "USDT выплачены"
                if status == "finished"
                else "xRocket отклонил выплату",
            )
        if (
            error
            or status == "failed"
            or status == "pending"
            and time.time() - c["created"] > 600
        ):
            alert = "Проверьте выплату " + c["id"] + " · " + (error or status)
            e.notify_mods(q, "payout-alert:" + c["id"], alert, c["id"])
            e.notify(q, "payout-alert:TECH_ID" + c["id"], os.getenv("TECH_ID"), alert, c["id"])
            if not q(
                "SELECT 1 FROM audit WHERE action=? AND ref=?",
                ("xRocket " + (error or status), c["id"]),
            ).fetchone():
                e.note(q, 0, "xRocket " + (error or status), c["id"])


def premium_text(body, premium=True):
    """Escape a plain notice for HTML and swap known emoji for Hood's animated ones."""
    text = html.escape(body)
    for char in main.PREMIUM:
        text = text.replace(char, main.emoji(char, premium))
    return text


def live_caption(body, premium=True):
    """The stream-start text: first line bold, known emoji swapped for Hood's animated ones."""
    head, _, rest = html.escape(body).partition("\n")
    text = f"<b>{head}</b>\n{rest}" if rest else f"<b>{head}</b>"
    for char in main.PREMIUM:
        text = text.replace(char, main.emoji(char, premium))
    return text


async def deliver(http, n):
    with transaction(main.DB, write=True) as q:
        if not q(
            "UPDATE notices SET state='sending' WHERE key=? AND state='new'",
            (n["key"],),
        ).rowcount:
            return
        import social

        # The stream start always goes out; other types respect the viewer's switches.
        if not social.allowed(q, n["key"], n["tg"]):
            q("UPDATE notices SET state='skipped' WHERE key=?", (n["key"],))
            return
    extra = {}
    if n["ref"]:
        extra["reply_markup"] = {
            "inline_keyboard": [
                [
                    {
                        "text": "Открыть заявку",
                        "web_app": {"url": main.BASE + "/?case=" + n["ref"]},
                    }
                ]
            ]
        }
    try:
        image = None
        if n["key"].startswith("support:"):
            with transaction(main.DB) as q:
                image = q(
                    "SELECT m.src FROM messages s JOIN media m ON s.image=m.id WHERE s.id=?",
                    (n["key"][8:],),
                ).fetchone()
        if image:
            import json

            meta, data = image[0].split(",", 1)
            mime = meta[5:].split(";")[0]
            form = FormData()
            form.add_field("chat_id", str(n["tg"]))
            form.add_field("caption", n["body"][:1024])
            form.add_field("reply_markup", json.dumps(extra["reply_markup"]))
            form.add_field(
                "photo",
                base64.b64decode(data),
                filename="screen." + mime.split("/")[1],
                content_type=mime,
            )
            prefix = "test/" if os.getenv("TELEGRAM_TEST") == "1" else ""
            async with http.post(
                f"https://api.telegram.org/bot{main.BOT}/{prefix}sendPhoto", data=form
            ) as r:
                r.raise_for_status()
        elif n["key"].startswith(("live:", "gw-new:")):
            # Stream start and a new giveaway: a banner, the link as a button, and the app.
            live = n["key"].startswith("live:")
            link = re.search(r"https://(?:kick\.com|t\.me)/\S+", n["body"])
            label = "🟩 Смотреть на Kick" if live else "🎉 Участвовать"
            buttons = [[{"text": label, "url": link.group(0)}]] if link else []
            buttons.append([{"text": "🪙 Открыть приложение", "web_app": {"url": main.BASE}}])
            for premium in (True, False):
                # Premium emoji need the bot owner's Premium; retry plain if Telegram refuses.
                try:
                    await main.telegram(
                        http,
                        "sendPhoto",
                        chat_id=n["tg"],
                        photo=main.BASE + ("/art/live-banner.jpg" if live else "/art/giveaway-banner.jpg"),
                        caption=live_caption(n["body"], premium),
                        parse_mode="HTML",
                        reply_markup=main.keyboard(buttons, premium),
                    )
                    break
                except RuntimeError:
                    if not premium:
                        raise
        else:
            rows = None
            if n["key"].startswith("inventory:"):
                rows = [[{"text": "💼 Открыть инвентарь", "web_app": {"url": main.BASE + "/?screen=inventory"}}]]
            for premium in (True, False):
                if rows:
                    extra = {"reply_markup": main.keyboard(rows, premium)}
                try:
                    await main.telegram(
                        http,
                        "sendMessage",
                        chat_id=n["tg"],
                        text=premium_text(n["body"], premium),
                        parse_mode="HTML",
                        **extra,
                    )
                    break
                except RuntimeError:
                    if not premium:
                        raise
    except Exception as ex:
        # Telegram has no client idempotency key. Never replay ambiguous sends.
        state, error = "unknown", type(ex).__name__
    else:
        state, error = "sent", ""
    with transaction(main.DB, write=True) as q:
        q("UPDATE notices SET state=?,error=? WHERE key=?", (state, error, n["key"]))


async def sync_channels(http):
    with transaction(main.DB) as q:
        channels = e.rows(q, "SELECT id,slug,enabled FROM channels")
    async with http.post(
        "https://id.kick.com/oauth/token",
        data={
            "grant_type": "client_credentials",
            "client_id": main.CLIENT,
            "client_secret": main.SECRET,
        },
    ) as r:
        r.raise_for_status()
        headers = {"Authorization": "Bearer " + (await r.json())["access_token"]}
    base = "https://api.kick.com/public/v1"
    for ch in channels:
        cid = ch["id"]
        async with http.get(
            base + "/events/subscriptions",
            params={"broadcaster_user_id": cid},
            headers=headers,
        ) as r:
            r.raise_for_status()
            subs = [
                s for s in (await r.json())["data"] if s["broadcaster_user_id"] == cid
            ]
        missing = [
            {"name": evt, "version": 1}
            for evt in e.EVENTS
            if not any(s["event"] == evt for s in subs)
        ]
        if missing and ch["enabled"]:
            async with http.post(
                base + "/events/subscriptions",
                json={
                    "method": "webhook",
                    "events": missing,
                    "broadcaster_user_id": cid,
                },
                headers=headers,
            ) as r:
                r.raise_for_status()
                results = (await r.json())["data"]
                with transaction(main.DB, write=True) as q:
                    for item in results:
                        if item.get("subscription_id"):
                            q(
                                "INSERT INTO kick_subscriptions VALUES(?,?,?) ON CONFLICT(channel,event) DO UPDATE SET subscription=excluded.subscription",
                                (cid, item["name"], item["subscription_id"]),
                            )
                if not results or any(not s.get("subscription_id") for s in results):
                    raise ValueError("Kick не подключил все события")
        if not ch["enabled"]:
            with transaction(main.DB) as q:
                ours = [
                    r[0]
                    for r in q(
                        "SELECT subscription FROM kick_subscriptions WHERE channel=?",
                        (cid,),
                    )
                ]
            active = {s["id"] for s in subs}
            for sub in ours:
                if sub in active:
                    async with http.delete(
                        base + "/events/subscriptions",
                        params={"id": sub},
                        headers=headers,
                    ) as r:
                        r.raise_for_status()
            with transaction(main.DB, write=True) as q:
                q("DELETE FROM kick_subscriptions WHERE channel=?", (cid,))
            continue
        observed = e.now()
        async with http.get(
            base + "/channels", params={"broadcaster_user_id": cid}, headers=headers
        ) as r:
            r.raise_for_status()
            info = next(
                (
                    v
                    for v in (await r.json())["data"]
                    if v["broadcaster_user_id"] == cid
                ),
                None,
            )
        if not info:
            continue
        stream = info.get("stream") or {}
        if stream.get("is_live"):
            kick_events.record(
                main.DB,
                {
                    "broadcaster": {"user_id": cid},
                    "started_at": stream["start_time"],
                    "is_live": True,
                    "title": info["stream_title"],
                },
                "livestream.status.updated",
            )
        else:
            with transaction(main.DB, write=True) as q:
                q(
                    "UPDATE streams SET ended=? WHERE channel=? AND ended IS NULL AND started<?",
                    (observed, cid, observed),
                )


async def verify_live_exchange(http):
    with transaction(main.DB, write=True) as q:
        sample = q(
            """SELECT c.redemption,c.headers,c.body,l.tg,l.amount FROM exchange_check c
                    JOIN ledger l ON l.key='exchange:' || c.redemption
                    WHERE c.slot=1 AND c.checked IS NULL AND c.retry_after<=? AND l.amount>0""",
            (e.now(),),
        ).fetchone()
        if not sample:
            return
        q("UPDATE exchange_check SET retry_after=? WHERE slot=1", (e.now() + 600,))
    rid, headers, body, owner, amount = sample
    async with http.post(
        main.BASE + "/api/kick/events",
        headers=json.loads(headers),
        data=base64.b64decode(body),
    ) as response:
        if response.status != 204:
            return
    with transaction(main.DB, write=True) as q:
        entries = q(
            "SELECT tg,amount FROM ledger WHERE key=?", ("exchange:" + rid,)
        ).fetchall()
        if entries == [(owner, amount)]:
            q(
                "UPDATE exchange_check SET checked=?,headers='',body='' WHERE slot=1",
                (e.now(),),
            )
            e.note(q, 0, "Проверен повтор подписанного обмена Kick", rid)


async def bot_profile(http):
    """Put the support contact into the bot's description and bio, once per contact list."""
    contacts = e.support_contacts()
    if not contacts:
        return
    line = "Поддержка: " + ", ".join("@" + u for u in contacts)
    with transaction(main.DB) as q:
        if e.settings(q).get("bot_profile") == line:
            return
    full = (await main.telegram(http, "getMyDescription")).get("description", "")
    if line not in full:
        await main.telegram(http, "setMyDescription", description=(full.rstrip() + "\n\n" + line).strip()[:512])
    short = (await main.telegram(http, "getMyShortDescription")).get("short_description", "")
    if line not in short:
        # The bio holds 120 characters: Hood's text is shortened so the support always fits.
        room = 120 - len(line) - 3
        head = short.strip() if len(short.strip()) <= room else short.strip()[: room - 1].rstrip() + "…"
        await main.telegram(http, "setMyShortDescription", short_description=(head + " · " + line).strip(" ·"))
    with transaction(main.DB, write=True) as q:
        q(
            "INSERT INTO settings VALUES('bot_profile',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
            (json.dumps(line),),
        )


async def tick(http):
    with transaction(main.DB) as q:
        pending = e.rows(
            q, "SELECT * FROM notices WHERE state='new' ORDER BY created LIMIT 25"
        )
        orders = e.rows(
            q,
            "SELECT * FROM cases WHERE kind='usdt' AND status='working' ORDER BY created LIMIT 20",
        )
    with transaction(main.DB) as q:
        stopped = e.paused(q)
    if e.flag("usdt") and not stopped:
        for c in orders:
            await payout(http, c)
    try:
        import social

        with transaction(main.DB, write=True) as q:
            social.reminders(q)
    except Exception as ex:
        print("reminders:", type(ex).__name__, ex, flush=True)
    try:
        import giveaways

        await giveaways.tick(http)
    except Exception as ex:
        print("giveaways:", type(ex).__name__, ex, flush=True)
    for row in pending:
        await deliver(http, row)
    await verify_live_exchange(http)
    try:
        await bot_profile(http)
    except Exception as ex:
        print("profile:", type(ex).__name__, flush=True)
    return {"notifications": len(pending), "payouts": len(orders)}


async def run():
    main.setup()
    next_sync = 0
    async with ClientSession(timeout=ClientTimeout(total=12)) as http:
        while True:
            try:
                await tick(http)
            except Exception as ex:
                print("worker:", type(ex).__name__, flush=True)
            if main.CLIENT and time.monotonic() >= next_sync:
                next_sync = time.monotonic() + 60
                try:
                    await sync_channels(http)
                except Exception as ex:
                    print("sync:", type(ex).__name__, flush=True)
            await asyncio.sleep(3)


if __name__ == "__main__":
    asyncio.run(run())
