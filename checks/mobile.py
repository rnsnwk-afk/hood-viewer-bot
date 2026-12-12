import asyncio, threading, tempfile, time, sys, json, hmac
from urllib.parse import urlencode
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import os
import main, economy as e, viewer

os.environ.update(DATABASE_URL="", VERCEL="", HOOD_ID="6865197106", TECH_ID="200")
from aiohttp import web
from playwright.sync_api import sync_playwright
from storage import transaction

tmp = tempfile.TemporaryDirectory()
main.DB = tmp.name + "/test.db"
main.BOT = "9888:test"
main.setup()
with transaction(main.DB, True) as q:
    e.member(q, 123)
    viewer.edit(
        q,
        6865197106,
        "save_task",
        dict(
            id="follow",
            title="Канал Hood",
            instruction="Подписаться на канал",
            url="https://t.me/hoodhqm",
            kind="telegram",
            target="@hoodhqm",
            reward=20,
            period="once",
            enabled=True,
        ),
    )
    viewer.edit(q, 6865197106, "settings", {"nft_price": 10})
sent = []


async def telegram(http, method, **args):
    sent.append((method, args))
    if method == "getChatMember":
        return {"status": "member"}
    return True


main.telegram = telegram
# Capture /start via the real bot handler, with Telegram transport substituted.
asyncio.run(
    main.handle_update(
        None, {"message": {"chat": {"id": 123, "type": "private"}, "text": "/start"}}
    )
)


def server():
    app = main.app
    app.cleanup_ctx.clear()
    app["bot_name"] = "test_bot"
    app["http"] = None
    web.run_app(app, host="127.0.0.1", port=8192, handle_signals=False, print=None)


assert (
    sent[-1][0] in ("sendMessage", "sendPhoto")  # the welcome comes with the banner
    and sent[-1][1]["reply_markup"]["inline_keyboard"][0][0]["web_app"]
)
threading.Thread(target=server, daemon=True).start()
d = {"auth_date": str(int(time.time())), "user": json.dumps({"id": 123})}
d["hash"] = hmac.digest(
    hmac.digest(b"WebAppData", main.BOT.encode(), "sha256"),
    "\n".join(f"{k}={v}" for k, v in sorted(d.items())).encode(),
    "sha256",
).hex()
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
    page = b.new_page(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    )
    page.set_default_timeout(6500)
    page.route(
        "**/telegram-web-app.js",
        lambda r: r.fulfill(
            body="window.Telegram={WebApp:{initData:"
            + json.dumps(urlencode(d))
            + ",ready(){}}}"
        ),
    )
    page.on("pageerror", lambda err: print("JS ERROR", err))
    page.goto("http://127.0.0.1:8192")
    page.locator(".balance").wait_for()
    with transaction(main.DB, True) as q:
        q("INSERT INTO streams VALUES(67350895,1,NULL,'Тестовый эфир')")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.get_by_text("Тестовый эфир", exact=True).wait_for()
    with transaction(main.DB, True) as q:
        q("UPDATE streams SET ended=2")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.get_by_text("Тестовый эфир", exact=True).wait_for(state="detached")
    page.get_by_role("navigation").get_by_text("Задания").click()
    page.get_by_role("button", name="Канал Hood", exact=False).click()
    page.get_by_role("button", name="Проверить", exact=True).click()
    page.get_by_text("Завершено", exact=False).first.wait_for()
    page.locator("nav [data-go=home]").click()
    page.locator(".balance").click()
    page.get_by_role("heading", name="История монет").wait_for()
    page.locator("nav [data-go=shop]").click()
    page.get_by_role("button", name="Случайный NFT", exact=False).click()
    page.get_by_role("button", name="Оформить заказ").click()
    page.get_by_text("Сообщить о проблеме", exact=True).click()
    page.get_by_label("Сообщение", exact=True).fill("Проверка заказа")
    page.get_by_role("button", name="Отправить", exact=True).click()
    page.get_by_text("Обращение открыто").wait_for()
    d["user"] = json.dumps({"id": 200})
    d.pop("hash")
    d["hash"] = hmac.digest(
        hmac.digest(b"WebAppData", main.BOT.encode(), "sha256"),
        "\n".join(f"{k}={v}" for k, v in sorted(d.items())).encode(),
        "sha256",
    ).hex()
    page.goto("http://127.0.0.1:8192")
    page.get_by_role("button", name="Профиль").click()
    page.get_by_role("button", name="Админка", exact=False).click()
    page.get_by_role("button", name="Случайный NFT", exact=False).click()
    page.get_by_text("Сообщить о проблеме", exact=True).click()
    page.get_by_label("Сообщение", exact=True).fill("Ответ поддержки")
    page.get_by_role("button", name="Отправить", exact=True).click()
    page.get_by_text("Ответ поддержки", exact=True).wait_for()
    page.get_by_role("button", name="Закрыть обращение").click()
    page.get_by_text("Обращение закрыто", exact=True).wait_for()
    print(
        "PASS · 390x844 · /start, Telegram task, ledger, NFT, support; overflow=",
        page.evaluate("document.documentElement.scrollWidth>innerWidth"),
    )
    b.close()
