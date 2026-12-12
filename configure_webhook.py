"""Register the production bot after deployment."""
import asyncio
import os

from aiohttp import ClientSession

import main


async def configure():
    secret = os.environ["TELEGRAM_WEBHOOK_SECRET"]
    if not main.BOT or not main.BASE.startswith("https://") or not secret:
        raise RuntimeError("Set BOT_TOKEN, PUBLIC_URL and TELEGRAM_WEBHOOK_SECRET.")
    async with ClientSession() as http:
        await main.telegram(http, "setWebhook", url=main.BASE + "/api/telegram",
                            secret_token=secret, allowed_updates=["message","pre_checkout_query","callback_query"])
        await main.telegram(http, "setChatMenuButton", menu_button={
            "type":"web_app", "text":"Открыть", "web_app":{"url":main.BASE}})
    print("Webhook и кнопка меню настроены.")


if __name__ == "__main__":
    asyncio.run(configure())
