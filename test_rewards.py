import asyncio
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from aiohttp import web

import bot_actions
import economy as e
import jobs
import kick_events
import main
import viewer
from storage import transaction


class Rewards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(main, "DB", self.tmp.name + "/db"))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "DATABASE_URL": "",
                    "HOOD_ID": "100",
                    "TECH_ID": "200",
                    "ENABLE_USDT": "1",
                    "ENABLE_STARS": "1",
                    "TELEGRAM_TEST": "1",
                },
            )
        )
        main.setup()
        with transaction(main.DB, True) as q:
            for uid in (100, 200, 1):
                e.member(q, uid)
            for uid in (2, 3):
                e.member(q, uid, 1)
            viewer.edit(
                q,
                100,
                "settings",
                {
                    "case_min": 2,
                    "case_max": 2,
                    "friend_bonus": 6,
                    "nft_price": 10,
                    "usdt_price": 4,
                    "usdt_cents": 25,
                    "stars_price": 5,
                    "stars_coins": 15,
                },
            )
            e.entry(q, "initial", 1, 100, 0, "test")
            q("UPDATE channels SET chat=5,exchange=10")


    def test_emergency_stop(self):
        sent = []

        async def fake(http, method, **kw):
            sent.append((kw["chat_id"], kw["text"]))

        def say(uid, text):
            upd = {"message": {"chat": {"id": uid, "type": "private"}, "message_id": 1, "text": text}}
            return asyncio.run(bot_actions.handle(None, upd))

        with transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPForbidden):
                e.set_paused(q, 1, True, "x")
        with patch.object(main, "telegram", fake):
            self.assertTrue(say(200, "/off чиним кейсы"))
        self.assertIn("Бот остановлен", sent[-1][1])
        with transaction(main.DB, True) as q:
            self.assertEqual(e.paused(q), "чиним кейсы")
            self.assertTrue(viewer.dashboard(q, 1, "x")["paused"])
            self.assertTrue(q("SELECT 1 FROM notices WHERE key LIKE 'pause:%' AND tg=100").fetchone())
            self.assertFalse(bot_actions.payment(q, 1, "nope", "XTR", 1))
        with patch.object(main, "telegram", fake):
            self.assertTrue(say(100, "/on"))
        with transaction(main.DB, True) as q:
            self.assertEqual(e.paused(q), "")

    def test_staff_lookup_by_id_username_and_kick(self):
        with transaction(main.DB, True) as q:
            q("UPDATE members SET username='viewer_one' WHERE tg=1")
            q("INSERT INTO links VALUES(1,555,'KickNick')")
            q("UPDATE members SET qualified=1 WHERE tg=2")
        sent = []

        async def fake(http, method, **kw):
            sent.append((kw["chat_id"], kw["text"]))

        def say(uid, text):
            upd = {"message": {"chat": {"id": uid, "type": "private"}, "message_id": 1, "text": text}}
            return asyncio.run(bot_actions.handle(None, upd))

        with patch.object(main, "telegram", fake):
            for query in ("1", "@viewer_one", "kicknick", "555", "/user viewer_one"):
                self.assertTrue(say(100, query))
            self.assertFalse(say(1, "555"))
            self.assertTrue(say(200, "nobody_here"))
        cards = [t for uid, t in sent if uid == 100]
        self.assertEqual(len(cards), 5)
        for t in cards:
            self.assertIn("<code>1</code>", t)
            self.assertIn("KickNick", t)
            self.assertIn("Рефералов: 2, засчитано 1", t)
            self.assertIn("100", t)
        self.assertIn("Никого не нашёл", sent[-1][1])
    def test_referrals_and_late_redemption(self):
        event = {
            "id": "exchange",
            "redeemed_at": "2026-11-28T12:00:00Z",
            "reward": {"title": "Монеты в приложении", "id": "gift", "cost": 50},
            "broadcaster": {"user_id": 67350895},
            "redeemer": {"user_id": 22},
            "status": "accepted",
        }
        kick_events.record(main.DB, event)
        kick_events.record(main.DB, event)
        with transaction(main.DB, True) as q:
            e.qualify(q, 2)
            q("INSERT INTO links VALUES(2,22,'two')")
            e.linked(q, 2, 22)
            e.linked(q, 2, 22)
            self.assertEqual(e.balance(q, 2), (12, 0))
            e.linked(q, 3, 33)
            e.qualify(q, 3)
            self.assertEqual(e.balance(q, 1), (116, 0))
            e.linked(q, 3, 44)
            e.member(q, 4, 1)
            e.linked(q, 4, 22)
            e.qualify(q, 4)
            self.assertEqual(e.balance(q, 1), (116, 0))
            self.assertEqual(e.balance(q, 4), (0, 0))
            e.member(q, 2, 3)
            self.assertEqual(
                q("SELECT inviter FROM members WHERE tg=2").fetchone()[0], 1
            )

    def test_stream_crosses_midnight(self):
        start = {
            "started_at": "2026-11-27T20:55:30Z",
            "is_live": True,
            "title": "Hood",
            "broadcaster": {"user_id": 67350895},
        }
        with transaction(main.DB, True) as q:
            q("INSERT INTO links VALUES(1,11,'one')")
        for _ in range(2):
            kick_events.record(main.DB, start, "livestream.status.updated")
        chat = {"sender": {"user_id": 11}, "broadcaster": start["broadcaster"]}
        for at in ("2026-11-27T20:59:40Z", "2026-11-27T21:00:20Z"):
            kick_events.record(main.DB, dict(chat, created_at=at), "chat.message.sent")
        kick_events.record(
            main.DB,
            dict(start, is_live=False, ended_at="2026-11-27T22:00:00Z"),
            "livestream.status.updated",
        )
        kick_events.record(main.DB, start, "livestream.status.updated")
        with transaction(main.DB) as q:
            self.assertEqual(e.balance(q, 1), (105, 0))
            self.assertEqual(len(viewer.dashboard(q, 1, "Hood")["live"]), 0)
            # One stream start despite the repeated event, and one coins summary after it.
            self.assertEqual(
                q("SELECT COUNT(*) FROM notices WHERE tg=1 AND key LIKE 'live:%'").fetchone()[0], 1
            )
            self.assertEqual(
                q("SELECT body FROM notices WHERE tg=1 AND key LIKE 'coins:%'").fetchone()[0][:25],
                "🪙 За эфир начислено 5 мон",
            )

    def test_chat_pays_per_ten_minutes(self):
        start = {
            "started_at": "2026-11-28T18:00:00Z",
            "is_live": True,
            "title": "Hood",
            "broadcaster": {"user_id": 67350895},
        }
        with transaction(main.DB, True) as q:
            q("INSERT INTO links VALUES(1,11,'one')")
        kick_events.record(main.DB, start, "livestream.status.updated")
        chat = {"sender": {"user_id": 11}, "broadcaster": start["broadcaster"]}
        # 01:05 … 09:00 share the first 10-minute window; 31:59 is window 3.
        for at in ("01:05", "01:50", "02:00", "09:00", "31:59"):
            message = dict(chat, created_at=f"2026-11-28T18:{at}Z")
            kick_events.record(main.DB, message, "chat.message.sent")
            kick_events.record(main.DB, message, "chat.message.sent")  # redelivery
        kick_events.record(
            main.DB,
            dict(start, is_live=False, ended_at="2026-11-28T18:35:00Z"),
            "livestream.status.updated",
        )
        # After the stream ends nothing is paid.
        kick_events.record(main.DB, dict(chat, created_at="2026-11-28T18:50:00Z"), "chat.message.sent")
        with transaction(main.DB) as q:
            self.assertEqual(e.balance(q, 1), (100 + 2 * 5, 0))
            self.assertEqual(q("SELECT count FROM kick_seen WHERE event='chat.message.sent'").fetchone()[0], 11)

    def test_order_race_and_support(self):
        with transaction(main.DB, True) as q:
            cid = e.take_order(q, 1, "nft", "fixed-key")
            self.assertEqual(e.take_order(q, 1, "nft", "fixed-key"), cid)
            self.assertEqual(e.balance(q, 1), (90, 10))

        def run(uid, a):
            try:
                with transaction(main.DB, True) as q:
                    viewer.action(q, uid, a, {"id": cid}, "test")
                return 1
            except web.HTTPException:
                return 0

        with ThreadPoolExecutor() as pool:
            outcomes = [pool.submit(run, 1, "cancel"), pool.submit(run, 100, "work")]
            self.assertEqual(sum(f.result() for f in outcomes), 1)
        with transaction(main.DB, True) as q:
            card = viewer.details(q, 1, cid)
            self.assertEqual(card["detail"], "")
            if card["status"] == "working":
                viewer.action(
                    q, 100, "fail", {"id": cid, "reason": "Ошибка выдачи"}, "test"
                )
            self.assertEqual(e.balance(q, 1), (100, 0))
            e.add_message(q, 1, cid, "Проверка")
            viewer.action(q, 200, "close", {"id": cid}, "test")
            e.add_message(q, 1, cid, "Снова")
            self.assertFalse(viewer.details(q, 1, cid)["ticket"])

    def test_screenshot_permissions(self):
        with transaction(main.DB, True) as q:
            viewer.edit(
                q,
                100,
                "save_task",
                dict(
                    id="s",
                    kind="screen",
                    title="Снимок",
                    instruction="Дата",
                    url="",
                    target="",
                    reward=7,
                    period="once",
                    enabled=True,
                ),
            )
            _, c = e.task_case(q, 1, "s")
            submit = {"id": c["id"], "image": "data:image/jpeg;base64,/9j/2Q=="}
            viewer.action(q, 1, "submit", submit, "test")
            with self.assertRaises(web.HTTPForbidden):
                viewer.action(q, 200, "review", {"id": c["id"], "accept": True}, "test")
            viewer.action(
                q,
                100,
                "review",
                {"id": c["id"], "accept": False, "reason": "Нужна дата"},
                "test",
            )
            viewer.action(q, 1, "submit", submit, "test")
            viewer.action(q, 100, "review", {"id": c["id"], "accept": True}, "test")
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 100, "review", {"id": c["id"], "accept": True}, "test")
            self.assertEqual(e.balance(q, 1), (107, 0))

    def test_screenshot_with_account_id(self):
        task = dict(
            id="casino",
            kind="screen",
            title="Площадка",
            instruction="Скриншот и ID",
            url="",
            target="",
            reward=9,
            period="once",
            enabled=True,
            ask_id=True,
        )
        image = "data:image/jpeg;base64,/9j/2Q=="
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "save_task", task)
            _, c = e.task_case(q, 1, "casino")
            # The ID is required and must look like an ID, not a sentence.
            for bad in ("", "мой пароль 123"):
                with self.assertRaises(web.HTTPBadRequest):
                    viewer.action(q, 1, "submit", {"id": c["id"], "image": image, "account": bad}, "test")
            viewer.action(q, 1, "submit", {"id": c["id"], "image": image, "account": " 77123 "}, "test")
            card = viewer.details(q, 100, c["id"])
            self.assertEqual((card["account"], card["ask_id"], card["status"]), ("77123", True, "review"))
            notice = q("SELECT body FROM notices WHERE key LIKE 'review:%'").fetchone()[0]
            self.assertIn("ID аккаунта: 77123", notice)
            # Another viewer cannot read the ID.
            with self.assertRaises(web.HTTPForbidden):
                viewer.details(q, 2, c["id"])
            viewer.action(q, 100, "review", {"id": c["id"], "accept": True}, "test")
            self.assertEqual(e.balance(q, 1), (109, 0))
            # The flag only applies to screenshot tasks.
            viewer.edit(q, 100, "save_task", dict(task, id="tg", kind="telegram", target="@hood"))
            self.assertEqual(q("SELECT ask_id FROM tasks WHERE id='tg'").fetchone()[0], 0)

    def test_account_column_migration_is_idempotent(self):
        with transaction(main.DB, True) as q:
            self.assertFalse(e.add_column(q, "tasks", "ask_id", "INTEGER NOT NULL DEFAULT 0"))
        main.setup()
        with transaction(main.DB) as q:
            # Seeded casino drafts ask for an account ID.
            self.assertEqual(
                q("SELECT COUNT(*) FROM tasks WHERE gated=1 AND ask_id=1").fetchone()[0], 3
            )
            # The UP-X draft ships with the referral link and promo code, still switched off.
            self.assertEqual(
                q("SELECT url,promo,enabled FROM tasks WHERE title='UP-X'").fetchone(),
                ("https://up-click-me.top/thgv6qa5c", "HOODBONUS24", 0),
            )

    def test_project_deposits(self):
        image = "data:image/jpeg;base64,/9j/2Q=="
        task = dict(id="upx", kind="screen", title="UP-X", instruction="Скриншот", url="https://up-click-me.top/thgv6qa5c",
                    target="", reward=50, period="once", enabled=True, gated=True, ask_id=True, promo="HOODBONUS24",
                    dep_tiers={"100": 30, "500": 175, "1000": 400, "2000": 900, "4000": 2000, "8000": 4400, "16000": 9600, "32000": 20800, "50000": 35000})
        deposit = {"task": "upx", "amount": 150, "image": image, "key": "deposit-key-1"}
        with patch.dict(os.environ, {"ENABLE_REGISTRATION_TASKS": "1", "TEST_ECONOMY": "1"}), transaction(main.DB, True) as q:
            viewer.edit(q, 100, "save_task", task)
            # No deposits before Hood accepts the registration.
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 1, "deposit", deposit, "test")
            _, reg = e.task_case(q, 1, "upx")
            viewer.action(q, 1, "submit", {"id": reg["id"], "image": image, "account": "77123"}, "test")
            viewer.action(q, 100, "review", {"id": reg["id"], "accept": True}, "test")
            self.assertEqual(e.balance(q, 1), (150, 0))
            # A double tap with the same key makes one deposit claim.
            cid = viewer.action(q, 1, "deposit", deposit, "test")["id"]
            self.assertEqual(viewer.action(q, 1, "deposit", deposit, "test")["id"], cid)
            card = viewer.details(q, 1, cid)
            self.assertEqual((card["status"], card["detail"], card["account"]), ("review", "150", "77123"))
            self.assertIn("Сумма: 150 ₽", q("SELECT body FROM notices WHERE key=?", ("deposit:" + cid + ":100",)).fetchone()[0])
            # The registration task still reads as done, not replaced by the deposit.
            self.assertEqual(e.task_case(q, 1, "upx")[1]["id"], reg["id"])
            # Only Hood credits deposits, once, for the amount seen on the screenshot.
            with self.assertRaises(web.HTTPForbidden):
                viewer.action(q, 200, "review_deposit", {"id": cid, "accept": True, "amount": 150}, "test")
            viewer.action(q, 100, "review_deposit", {"id": cid, "accept": True, "amount": 100}, "test")
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 100, "review_deposit", {"id": cid, "accept": True, "amount": 100}, "test")
            self.assertEqual(e.balance(q, 1), (180, 0))  # 100 ₽ reaches the first tier: 30
            self.assertIn("заявлено 150 ₽", e.get_case(q, cid)["reason"])
            # Bigger deposit, more coins; a rejected one pays nothing.
            big = viewer.action(q, 1, "deposit", dict(deposit, amount=1000, key="deposit-key-2"), "test")["id"]
            viewer.action(q, 100, "review_deposit", {"id": big, "accept": True, "amount": 1000}, "test")
            bad = viewer.action(q, 1, "deposit", dict(deposit, amount=500, key="deposit-key-3"), "test")["id"]
            viewer.action(q, 100, "review_deposit", {"id": bad, "accept": False, "reason": "Не видно суммы"}, "test")
            self.assertEqual(e.balance(q, 1), (580, 0))  # 1 000 ₽ tier: 400
            # Renaming the task kind must not touch deposit claims.
            viewer.edit(q, 100, "save_task", dict(task, kind="telegram", target="@hood"))
            self.assertEqual(e.get_case(q, big)["kind"], "deposit")
        # With the gate closed, deposits are refused.
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "save_task", task)
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 1, "deposit", dict(deposit, key="deposit-key-4"), "test")

    def test_deposit_tiers(self):
        table = '{"100": 30, "500": 175, "1000": 400, "2000": 900, "4000": 2000, "8000": 4400, "16000": 9600, "32000": 20800, "50000": 35000}'
        cases = {99: 0, 100: 30, 499: 30, 500: 175, 999: 175, 1000: 400, 2000: 900, 3999: 900,
                 4000: 2000, 8000: 4400, 16000: 9600, 32000: 20800, 49999: 20800, 50000: 35000, 250000: 35000}
        for amount, coins in cases.items():
            self.assertEqual(e.deposit_coins(table, amount), coins, amount)
        # Broken or empty tables pay nothing instead of crashing.
        self.assertEqual(e.deposit_coins("", 1000), 0)
        self.assertEqual(e.deposit_coins("not json", 1000), 0)
        self.assertEqual(e.deposit_coins('{"1000": -5}', 1000), 0)

    def test_task_completion_cap(self):
        task = dict(id="ad", kind="screen", title="Запуск", instruction="Скриншот", url="",
                    target="", reward=10, period="once", enabled=True, cap=2)
        image = "data:image/jpeg;base64,/9j/2Q=="
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "save_task", task)
            cases = []
            for uid in (1, 2, 3):
                _, c = e.task_case(q, uid, "ad")
                viewer.action(q, uid, "submit", {"id": c["id"], "image": image}, "test")
                cases.append(c)
            self.assertEqual(viewer.dashboard(q, 1, "Hood")["tasks"][0]["left"], 2)
            for c in cases[:2]:
                viewer.action(q, 100, "review", {"id": c["id"], "accept": True}, "test")
            # Second confirmed completion uses the last slot and closes the task.
            self.assertEqual(q("SELECT enabled FROM tasks WHERE id='ad'").fetchone()[0], 0)
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 100, "review", {"id": cases[2]["id"], "accept": True}, "test")
            self.assertEqual(e.balance(q, 3), (0, 0))
            # Without a cap nothing closes.
            viewer.edit(q, 100, "save_task", dict(task, id="free", cap=0))
            self.assertIsNone([t for t in viewer.dashboard(q, 1, "Hood")["tasks"] if t["id"] == "free"][0]["left"])

    def test_friend_goal_bonus(self):
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"friend_goal": 100, "friend_goal_bonus": 500})
            before = e.balance(q, 1)[0]
            # Bought coins and refunds don't count towards the goal.
            e.entry(q, "stars:charge-x", 2, 90, 0, "Stars")
            e.entry(q, "settle:refund-x", 2, 50, 0, "Возврат")
            e.entry(q, "task:a", 2, 60, 0, "Задание")
            self.assertEqual(e.balance(q, 1)[0], before)
            e.entry(q, "task:b", 2, 40, 0, "Задание")
            self.assertEqual(e.balance(q, 1)[0], before + 500)
            e.entry(q, "task:c", 2, 999, 0, "Задание")
            self.assertEqual(e.balance(q, 1)[0], before + 500)  # once only
            peer = [p for p in viewer.dashboard(q, 1, "Hood")["peers"] if p["tg"] == 2][0]
            self.assertEqual(peer["total"], 1099)
            self.assertGreaterEqual(peer["earned"], 500)

    def test_friend_goal_case(self):
        with transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPBadRequest):
                viewer.edit(q, 100, "settings", {"goal_case_min": 900, "goal_case_max": 100})
            viewer.edit(q, 100, "settings", {"friend_goal": 100, "friend_goal_bonus": 0, "goal_case_min": 300, "goal_case_max": 700})
            before = e.balance(q, 1)[0]
            e.entry(q, "task:case-a", 2, 150, 0, "Задание")
            got = e.balance(q, 1)[0] - before
            self.assertTrue(300 <= got <= 700, got)
            e.entry(q, "task:case-b", 2, 150, 0, "Задание")
            self.assertEqual(e.balance(q, 1)[0] - before, got)  # once only
            reason = q("SELECT reason FROM ledger WHERE key='friend-goal:2'").fetchone()[0]
            self.assertIn("Кейс за друга", reason)

    def test_bonus_payout_and_price_by_nominal(self):
        with patch.dict(os.environ, {"ENABLE_BONUS": "1", "TEST_ECONOMY": "1"}), transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"bonus_price": 10, "bonus4800_price": 25})
            # 3 200 ₽ scales the 1 600 ₽ price; 4 800 ₽ has its own price.
            before = e.balance(q, 1)[0]
            cid = e.take_order(q, 1, "bonus", "bonus-key-1", 1600)
            self.assertEqual(e.balance(q, 1)[0], before - 10)
            lost = e.take_order(q, 1, "bonus", "bonus-key-2", 3200)
            self.assertEqual(e.get_case(q, lost)["price"], 20)
            self.assertEqual(e.get_case(q, e.take_order(q, 1, "bonus", "bonus-key-3", 4800))["price"], 25)
            # No address anywhere: moderators contact the viewer to pay.
            viewer.action(q, 100, "work", {"id": cid}, "test")
            viewer.action(q, 100, "deliver", {"id": cid, "result": 2400, "rate": "87,28"}, "test")
            reason = e.get_case(q, cid)["reason"]
            self.assertIn("ваши 50% = 400 ₽ ≈ 4.58 USDT", reason)
            self.assertIn("свяжемся", reason)
            self.assertEqual(e.settings(q)["usdt_rub"], 87.28)
            viewer.action(q, 100, "work", {"id": lost}, "test")
            viewer.action(q, 100, "deliver", {"id": lost, "result": 3000, "rate": "87.28"}, "test")
            self.assertIn("выплаты нет", e.get_case(q, lost)["reason"])
            self.assertEqual(e.bonus_payout({"detail": "1600"}, 2400, 87.28), (800, 400, 4.58))

    def test_case_cost_from_coin_rate(self):
        # 25 000 coins at 1 000 coins per dollar: the case is worth 25 $; RTP 70% → average 17.5 $.
        cfg = {"cashcase_price": 25000, "coins_per_usd": 1000, "cashcase_rtp": 70, "cashcase_min_cents": 100, "cashcase_max_cents": 10000}
        self.assertEqual(e.case_cost_cents(cfg), 2500)
        prizes = [e.cashcase_prize(cfg, i / 20000) for i in range(20000)]
        self.assertAlmostEqual(sum(prizes) / len(prizes), 1750, delta=20)
        # Not configured: hidden from the shop.
        with patch.dict(os.environ, {"ENABLE_CASHCASE": "1", "TEST_ECONOMY": "1"}), transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"cashcase_price": 25000, "cashcase_max_cents": 100})
            self.assertNotIn("cashcase", viewer.dashboard(q, 1, "Hood")["products"])
            viewer.edit(q, 100, "settings", {"coins_per_usd": 1000, "cashcase_rtp": 70, "cashcase_max_cents": 10000})
            self.assertIn("cashcase", viewer.dashboard(q, 1, "Hood")["products"])

    def test_cashcase_odds(self):
        cfg = {"cashcase_min_cents": 5, "cashcase_max_cents": 100, "cashcase_cost_cents": 15, "cashcase_rtp": 100, "cashcase_bonus_chance": 5}
        odds = e.cashcase_odds(cfg)
        self.assertEqual(odds[0], {"label": "Бонуска 1 600 ₽", "chance": 5.0, "cents": 0, "bonus": 1600})
        self.assertAlmostEqual(sum(o["chance"] for o in odds), 100, delta=0.1)
        # Round prizes only, the biggest is the rarest and every step is rarer than the one below.
        labels = [o["label"] for o in odds[1:]]
        self.assertEqual(labels[0], "1 USDT")
        self.assertEqual(labels[-1], "0.05 USDT")
        chances = [o["chance"] for o in odds[1:]]
        self.assertEqual(chances, sorted(chances))
        # The real draw matches the table and its average is RTP% of the cost.
        rolls = [e.cashcase_prize(cfg, i / 50000) for i in range(50000)]
        self.assertTrue(set(rolls) <= {5, 10, 15, 20, 25, 30, 40, 50, 75, 100})
        self.assertAlmostEqual(sum(rolls) / len(rolls), 15, delta=0.2)
        self.assertAlmostEqual(rolls.count(100) / len(rolls) * 95, odds[1]["chance"], delta=0.2)
        self.assertEqual(e.cashcase_odds({}), [])

    def test_cashcase_can_drop_bonus(self):
        with patch.dict(os.environ, {"ENABLE_CASHCASE": "1", "TEST_ECONOMY": "1"}), transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"cashcase_price": 5, "cashcase_max_cents": 100, "cashcase_cost_cents": 50, "cashcase_rtp": 80, "cashcase_bonus_chance": 100})
            cid = e.take_order(q, 1, "cashcase", "case-key-1")
            self.assertIn("Выпала бонуска", e.get_case(q, cid)["reason"])
            won = q("SELECT id,price,detail,status FROM cases WHERE kind='bonus' AND tg=1").fetchone()
            self.assertEqual(won[1:], (0, "1600", "waiting"))
            viewer.edit(q, 100, "settings", {"cashcase_bonus_chance": 0})
            other = e.take_order(q, 1, "cashcase", "case-key-2")
            self.assertEqual(e.get_case(q, other)["status"], "waiting")

    def test_cashcase_prize_list_and_bonus_nominals(self):
        cfg = {"cashcase_prizes": "5 10 15 20 25 35 50 100", "cashcase_cost_cents": 2000, "cashcase_rtp": 70,
               "cashcase_bonus_chance": 3, "cashcase_bonus3200_chance": 2, "cashcase_bonus4800_chance": 1}
        odds = e.cashcase_odds(cfg)
        self.assertEqual([o["bonus"] for o in odds[:3]], [4800, 3200, 1600])
        self.assertEqual([o["label"] for o in odds[3:]], [f"{v} USDT" for v in (100, 50, 35, 25, 20, 15, 10, 5)])
        self.assertAlmostEqual(sum(o["chance"] for o in odds), 100, delta=0.1)
        rolls = [e.cashcase_prize(cfg, i / 50000) for i in range(50000)]
        self.assertEqual(set(rolls), {500, 1000, 1500, 2000, 2500, 3500, 5000, 10000})
        self.assertAlmostEqual(sum(rolls) / len(rolls), 1400, delta=15)
        # Too cheap for the smallest prize: the case is off instead of paying 5 $ every time.
        self.assertEqual(e.cashcase_odds(dict(cfg, cashcase_cost_cents=100)), [])
        with patch.dict(os.environ, {"ENABLE_CASHCASE": "1", "TEST_ECONOMY": "1"}), transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPBadRequest):
                viewer.edit(q, 100, "settings", dict(cfg, cashcase_cost_cents=100))
            with self.assertRaises(web.HTTPBadRequest):
                viewer.edit(q, 100, "settings", dict(cfg, cashcase_prizes="5 abc"))
            with self.assertRaises(web.HTTPBadRequest):
                viewer.edit(q, 100, "settings", dict(cfg, cashcase_bonus3200_chance=99))
            viewer.edit(q, 100, "settings", dict(cfg, cashcase_prizes="10, 5  100", cashcase_price=5,
                                                 cashcase_bonus_chance=0, cashcase_bonus4800_chance=0, cashcase_bonus3200_chance=100))
            self.assertEqual(e.settings(q)["cashcase_prizes"], "5 10 100")
            cid = e.take_order(q, 1, "cashcase", "case-list-1")
            self.assertEqual(e.get_case(q, cid)["detail"], "bonus3200")
            self.assertIn("3 200", e.get_case(q, cid)["reason"])
            won = q("SELECT detail FROM cases WHERE kind='bonus' AND tg=1").fetchone()
            self.assertEqual(won[0], "3200")

    def test_cashcase_rtp_and_payout(self):
        cfg = {"cashcase_min_cents": 10, "cashcase_max_cents": 10000, "cashcase_cost_cents": 500, "cashcase_rtp": 60}
        # The average prize is RTP% of the cost; the maximum is rare.
        rolls = [i / 20000 for i in range(20000)]
        prizes = [e.cashcase_prize(cfg, r) for r in rolls]
        self.assertAlmostEqual(sum(prizes) / len(prizes), 300, delta=6)
        self.assertEqual(min(prizes), 10)
        self.assertGreater(max(prizes), 9900)
        self.assertLess(sum(p > 5000 for p in prizes) / len(prizes), 0.03)
        self.assertEqual(e.cashcase_prize(dict(cfg, cashcase_rtp=1)), 10)
        with self.assertRaises(web.HTTPBadRequest):
            e.cashcase_prize(dict(cfg, cashcase_rtp=0))
        with patch.dict(os.environ, {"ENABLE_CASHCASE": "1", "TEST_ECONOMY": "1"}), transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPBadRequest):
                viewer.edit(q, 100, "settings", {"cashcase_rtp": 150})
            viewer.edit(q, 100, "settings", dict(cfg, cashcase_price=5, cashcase_bonus_chance=0))
            before = e.balance(q, 1)
            cid = e.take_order(q, 1, "cashcase", "case-rtp-1")
            c = e.get_case(q, cid)
            self.assertTrue(10 <= int(c["detail"]) <= 10000)
            self.assertEqual(e.balance(q, 1), (before[0] - 5, before[1] + 5))
            # The win is decided: the viewer cannot cancel to get the coins back.
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 1, "cancel", {"id": cid}, "test")
            self.assertTrue(q("SELECT 1 FROM notices WHERE key LIKE ?", ("order:" + cid + "%",)).fetchone())
            q("UPDATE members SET username='winner_1' WHERE tg=1")
            card = viewer.details(q, 100, cid)
            self.assertEqual(card["owner_name"], "@winner_1")
            self.assertNotIn("owner_name", viewer.details(q, 1, cid))
            # No address needed: moderators contact the winner and pay where asked.
            viewer.action(q, 100, "work", {"id": cid}, "test")
            viewer.action(q, 100, "deliver", {"id": cid}, "test")
            c = e.get_case(q, cid)
            self.assertEqual(c["status"], "done")
            self.assertIn("USDT выдан", c["reason"])
            self.assertEqual(viewer.dashboard(q, 1, "Hood")["support_contacts"], [])
            with patch.dict(os.environ, {"SUPPORT_USERNAMES": "@fxl1d, MUNETMHE, bad name"}):
                self.assertEqual(viewer.dashboard(q, 1, "Hood")["support_contacts"], ["fxl1d", "MUNETMHE"])

    def test_start_sends_banner(self):
        import asyncio
        from unittest.mock import AsyncMock

        with transaction(main.DB, True) as q:
            q("UPDATE channels SET chat=10")
        start = {"message": {"chat": {"id": 5, "type": "private"}, "text": "/start"}}
        sent = AsyncMock(return_value={})
        with patch.object(main, "telegram", sent):
            asyncio.run(main.handle_update(None, start))
        method, args = sent.call_args.args[1], sent.call_args.kwargs
        self.assertEqual(method, "sendPhoto")
        self.assertTrue(args["photo"].endswith("/art/start-banner.jpg"))
        self.assertIn("+10 монет</b> за каждые 10 минут в чате", args["caption"])
        self.assertLessEqual(len(args["caption"]), 1024)
        # Premium emoji refused, then the photo too: falls back to plain text.
        calls = []

        async def refuse(http, method, **kw):
            calls.append((method, "tg-emoji" in kw.get("caption", kw.get("text", ""))))
            if method == "sendPhoto":
                raise RuntimeError("Telegram sendPhoto: HTTP 400")

        with patch.dict(os.environ, {"PREMIUM_EMOJI": '{"🪙": "123"}'}), patch.object(main, "telegram", refuse):
            asyncio.run(main.handle_update(None, start))
        self.assertEqual(calls, [("sendPhoto", True), ("sendPhoto", False), ("sendMessage", False)])

    def test_price_editor(self):
        with transaction(main.DB, True) as q:
            self.assertEqual(e.role(123456789), "prices")
            viewer.edit(q, 123456789, "settings", {"nft_price": 7, "bonus_price": 9})
            self.assertEqual(e.settings(q)["nft_price"], 7)
            for a, d in (("settings", {"friend_bonus": 1}), ("settings", {"nft_price": 1, "contact": ""}),
                         ("delete_task", {"id": "x"})):
                with self.assertRaises(web.HTTPForbidden):
                    viewer.edit(q, 123456789, a, d)
            self.assertEqual(e.settings(q)["nft_price"], 7)
            e.member(q, 123456789)
            self.assertEqual(viewer.dashboard(q, 123456789, "Hood")["admin"], {"prices_only": True})

    def test_twins_groups_by_phone_and_network(self):
        import twins

        phone = {"dev": "phone-aaaaaaaa", "fp": "UA|393x873|Europe/Moscow|ru|8|android|gpu|123", "label": "android · SM-A525F · 393×873"}
        with transaction(main.DB, True) as q:
            q("UPDATE members SET username='alice' WHERE tg=2")
            twins.record(q, 2, {"x-forwarded-for": "10.0.0.7, 1.1.1.1"}, phone)
            twins.record(q, 3, {"x-real-ip": "10.0.0.7"}, phone)
            twins.record(q, 3, {"x-real-ip": "10.0.0.7"}, phone)
            # Same network only: a weak hint, shown low.
            twins.record(q, 1, {"x-real-ip": "10.0.0.9"}, {"dev": "other-bbbbbbbb", "fp": "x" * 30})
            e.member(q, 4)
            twins.record(q, 4, {"x-real-ip": "10.0.0.9"}, {"dev": "third-cccccccc", "fp": "y" * 30})
            self.assertEqual(q("SELECT hits FROM devices WHERE tg=3 AND kind='dev'").fetchone()[0], 2)
            self.assertNotIn("10.0.0.7", str(q("SELECT * FROM devices").fetchall()))
            groups = viewer.action(q, 100, "twins", {}, "bot")["groups"]
            self.assertEqual([g["pct"] for g in groups], [95, 30])
            top = groups[0]
            self.assertEqual({p["tg"] for p in top["people"]}, {2, 3})
            why = top["pairs"][0]["why"]
            self.assertIn("один и тот же телефон", why)
            self.assertIn("один IP-адрес", why)
            self.assertTrue(any("SM-A525F" in w for w in why))
            # The order card shows the hint too.
            cid = e.token()
            q("INSERT INTO cases(id,tg,kind,title,status,created) VALUES(?,?,?,?,?,?)", (cid, 3, "nft", "x", "waiting", 1))
            card = viewer.action(q, 100, "card", {"id": cid}, "bot")
            self.assertTrue(any(m["tg"] == 2 and "телефон" in m["why"] for m in card["matches"]))
            # Viewers may not look; a moderator may hide a checked group.
            with self.assertRaises(web.HTTPForbidden):
                viewer.action(q, 2, "twins", {}, "bot")
            left = viewer.action(q, 100, "twins_ok", {"key": top["key"]}, "bot")["groups"]
            self.assertEqual([g["pct"] for g in left], [30])

    def test_twins_ignore_crowded_network(self):
        import twins

        with transaction(main.DB, True) as q:
            for uid in range(10, 20):
                e.member(q, uid)
                twins.record(q, uid, {"x-real-ip": "5.5.5.5"}, {"dev": f"dev-{uid}-xxxxxx"})
            self.assertEqual(twins.find(q), [])

    def test_moderators_and_bans(self):
        image = "data:image/jpeg;base64,/9j/2Q=="
        with patch.dict(os.environ, {"ADMIN_IDS": "300, 301"}), transaction(main.DB, True) as q:
            self.assertEqual((e.role(300), e.role(100), e.role(200), e.role(1)), ("admin", "hood", "tech", "viewer"))
        # OWNER_IDS get Hood's full access and Hood's notifications.
        with patch.dict(os.environ, {"OWNER_IDS": "400, 401"}):
            self.assertEqual((e.role(400), e.role(401), e.role(100)), ("hood", "hood", "hood"))
            self.assertEqual(set(e.moderators()), {"100", "400", "401"})
        # The tech admin listed as a moderator keeps answering tickets.
        with patch.dict(os.environ, {"ADMIN_IDS": "200"}):
            self.assertTrue(e.moderator(200) and e.support(200) and not e.support(300))
        with patch.dict(os.environ, {"ADMIN_IDS": "300, 301"}), transaction(main.DB, True) as q:
            e.member(q, 300)
            # Orders reach every moderator.
            cid = e.take_order(q, 1, "nft", "ban-test-order")
            notified = {r[0] for r in q("SELECT tg FROM notices WHERE key LIKE ?", ("order:" + cid + "%",))}
            self.assertEqual(notified, {100, 300, 301})
            # An admin moderates claims but cannot edit content.
            viewer.action(q, 300, "work", {"id": cid}, "test")
            with self.assertRaises(web.HTTPForbidden):
                viewer.edit(q, 300, "settings", {"nft_price": 1})
            # Viewers and tech cannot ban; nobody bans staff or themselves.
            for who in (1, 200):
                with self.assertRaises(web.HTTPForbidden):
                    viewer.action(q, who, "ban", {"tg": 2, "reason": "твинк"}, "test")
            for target in (300, 100, 200):
                with self.assertRaises(web.HTTPBadRequest):
                    viewer.action(q, 301, "ban", {"tg": target, "reason": "x"}, "test")
            # Twink 2 shares the platform ID with main account 3.
            viewer.edit(q, 100, "save_task", dict(id="s", kind="screen", title="Площадка", instruction="ID", url="",
                        target="", reward=7, period="once", enabled=True, ask_id=True))
            for uid in (2, 3):
                _, c = e.task_case(q, uid, "s")
                viewer.action(q, uid, "submit", {"id": c["id"], "image": image, "account": "555"}, "test")
            twink_case = e.task_case(q, 2, "s")[1]
            hints = viewer.details(q, 300, twink_case["id"])["matches"]
            self.assertIn({"tg": 3, "why": "тот же ID на площадке", "banned": ""}, hints)
            self.assertNotIn("matches", viewer.details(q, 2, twink_case["id"]))
            e.entry(q, "seed-twink", 2, 30, 0, "Тест")
            pending = e.take_order(q, 2, "nft", "twink-order")
            before = e.balance(q, 2)
            viewer.action(q, 300, "ban", {"tg": "2", "reason": "твинк аккаунта 3"}, "test")
            # Open claims and orders close without a prize; the reserve comes back.
            self.assertEqual(e.get_case(q, twink_case["id"])["status"], "rejected")
            self.assertEqual(e.get_case(q, pending)["status"], "cancelled")
            self.assertEqual(e.balance(q, 2), (before[0] + 10, 0))
            # A banned account earns nothing and the inviter gets nothing for it.
            inviter_before = e.balance(q, 1)
            e.entry(q, "task:after-ban", 2, 50, 0, "Задание")
            e.linked(q, 2, 2222)
            self.assertEqual(e.balance(q, 2), (before[0] + 10, 0))
            self.assertEqual(e.balance(q, 1), inviter_before)
            self.assertEqual(viewer.dashboard(q, 2, "Hood")["banned"], "твинк аккаунта 3")
            self.assertEqual([b["tg"] for b in viewer.dashboard(q, 300, "Hood")["admin"]["bans"]], [2])
            # Paid Stars are still credited; a new checkout is refused.
            star = e.take_order(q, 2, "stars", "twink-stars")
            self.assertFalse(bot_actions.payment(q, 2, star, "XTR", 5))
            self.assertTrue(bot_actions.payment(q, 2, star, "XTR", 5, "charge-ban"))
            # Unban restores earning from now on.
            viewer.action(q, 301, "unban", {"tg": 2}, "test")
            e.entry(q, "task:after-unban", 2, 50, 0, "Задание")
            self.assertEqual(viewer.dashboard(q, 2, "Hood")["banned"], "")

    def test_banned_viewer_is_refused(self):
        self.enterContext(patch.object(main, "BOT", "9888:test"))
        req = self._request(2, {"action": "order", "data": {"kind": "nft", "key": "blocked-order"}})
        with transaction(main.DB, True) as q:
            e.ban(q, 100, 2, "твинк")
        with self.assertRaises(web.HTTPForbidden):
            asyncio.run(viewer.endpoint(req))
        # Looking at the app is still allowed.
        state = asyncio.run(viewer.endpoint(self._request(2, {"action": "state"})))
        self.assertEqual(json.loads(state.body)["banned"], "твинк")

    def _request(self, uid, body):
        from types import SimpleNamespace
        from urllib.parse import urlencode
        import hmac as _hmac, time as _time
        d = {"auth_date": str(int(_time.time())), "user": json.dumps({"id": uid})}
        d["hash"] = _hmac.digest(_hmac.digest(b"WebAppData", b"9888:test", "sha256"),
                                 "\n".join(f"{k}={v}" for k, v in sorted(d.items())).encode(), "sha256").hex()

        async def read():
            return body
        return SimpleNamespace(headers={"X-Telegram-Init-Data": urlencode(d)}, json=read,
                               app={"bot_name": "Hood", "http": None})

    def test_project_promo_code(self):
        task = dict(id="p", kind="screen", title="UP-X", instruction="Скриншот", url="https://up-click-me.top/thgv6qa5c",
                    target="", reward=50, period="once", enabled=True, gated=True, ask_id=True, promo=" HOODBONUS24 ")
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "save_task", task)
            self.assertEqual(q("SELECT promo FROM tasks WHERE id='p'").fetchone()[0], "HOODBONUS24")
            with self.assertRaises(web.HTTPBadRequest):
                viewer.edit(q, 100, "save_task", dict(task, promo="код с пробелами"))
            # Projects stay hidden from viewers until the owner enables the gated flags.
            self.assertNotIn("p", [t["id"] for t in viewer.dashboard(q, 1, "Hood")["tasks"]])
            with patch.dict(os.environ, {"ENABLE_REGISTRATION_TASKS": "1", "TEST_ECONOMY": "1"}):
                shown = {t["id"]: t for t in viewer.dashboard(q, 1, "Hood")["tasks"]}
            self.assertEqual(shown["p"]["promo"], "HOODBONUS24")

    def test_stars_and_payout_reconciliation(self):
        with transaction(main.DB, True) as q:
            cid = e.take_order(q, 1, "stars", "invoice-key")
            for _ in range(2):
                self.assertTrue(bot_actions.payment(q, 1, cid, "XTR", 5, "charge"))
            self.assertEqual(e.balance(q, 1), (115, 0))
            oid = e.take_order(q, 1, "usdt", "transfer-key")
            c = e.get_case(q, oid)
        calls = []

        async def never(http, order):
            calls.append("unapproved")
            return "finished"

        # Unapproved orders are never paid.
        asyncio.run(jobs.payout(None, c, never))
        with transaction(main.DB) as q:
            self.assertEqual(e.get_case(q, oid)["status"], "waiting")
            self.assertEqual(e.balance(q, 1), (111, 4))
        calls.clear()
        with transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPForbidden):
                viewer.action(q, 1, "work", {"id": oid}, "test")
            viewer.action(q, 100, "work", {"id": oid}, "test")
            c = e.get_case(q, oid)
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 100, "fail", {"id": oid, "reason": "x"}, "test")

        async def mock(http, order):
            calls.append(order["id"])
            if len(calls) == 1:
                raise TimeoutError()
            return "finished"

        asyncio.run(jobs.payout(None, c, mock))
        asyncio.run(jobs.payout(None, c, mock))
        with transaction(main.DB, True) as q:
            self.assertEqual(calls, [oid, oid])
            self.assertEqual(e.balance(q, 1), (111, 0))
            refused = e.take_order(q, 1, "usdt", "refused-key")
            viewer.action(q, 100, "fail", {"id": refused, "reason": "Нет"}, "test")
            self.assertEqual(e.balance(q, 1), (111, 0))
            fid = e.take_order(q, 1, "usdt", "failed-key")
            viewer.action(q, 100, "work", {"id": fid}, "test")
            failed = e.get_case(q, fid)

        async def refusal(http, c):
            return "failed"

        asyncio.run(jobs.payout(None, failed, refusal))
        with transaction(main.DB) as q:
            self.assertEqual(e.balance(q, 1), (111, 0))
            self.assertEqual(
                q(
                    "SELECT COUNT(*) FROM notices WHERE key LIKE 'payout-alert:%'"
                ).fetchone()[0],
                4,
            )

    def test_partner_callback_retries_and_identity(self):
        from types import SimpleNamespace

        with transaction(main.DB, True) as q:
            viewer.edit(
                q,
                100,
                "save_task",
                dict(
                    id="p",
                    kind="partner",
                    title="Бот",
                    instruction="Нажмите Старт",
                    url="https://t.me/partnerbot",
                    reward=4,
                    period="once",
                    enabled=True,
                ),
            )
            started = viewer.action(q, 1, "begin", {"task": "p"}, "test")
        code = started["url"].split("start=")[1]

        async def payload():
            return {"telegram_id": 1, "code": code}

        req = SimpleNamespace(headers={"Authorization": "Bearer other"}, json=payload)
        with patch.dict(os.environ, {"PARTNER_KEYS": '{"p":"test-secret"}'}):
            with self.assertRaises(web.HTTPForbidden):
                asyncio.run(viewer.partner(req))
            req.headers["Authorization"] = "Bearer test-secret"
            asyncio.run(viewer.partner(req))
            asyncio.run(viewer.partner(req))
        with transaction(main.DB) as q:
            self.assertEqual(e.balance(q, 1), (104, 0))

    def test_daily_follows_use_signed_event_date(self):
        chan = 67350895
        event = {"broadcaster": {"user_id": chan}, "follower": {"user_id": 11}}
        with transaction(main.DB, True) as q:
            viewer.edit(
                q,
                100,
                "save_task",
                dict(
                    id="f",
                    kind="follow",
                    title="Фоллоу",
                    instruction="На Kick",
                    target=str(chan),
                    url="",
                    reward=3,
                    period="daily",
                    enabled=True,
                ),
            )
            q("INSERT INTO links VALUES(1,11,'one')")
        kick_events.record(main.DB, event, "channel.followed", "2020-01-01T00:00:00Z")
        with transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 1, "begin", {"task": "f"}, "test")
        kick_events.record(
            main.DB, event, "channel.followed", e.datetime.now(e.MSK).isoformat()
        )
        with transaction(main.DB, True) as q:
            viewer.action(q, 1, "begin", {"task": "f"}, "test")
            viewer.action(q, 1, "begin", {"task": "f"}, "test")
            self.assertEqual(e.balance(q, 1), (103, 0))
            viewer.edit(q, 100, "delete_task", {"id": "f"})
            self.assertFalse(viewer.dashboard(q, 1, "test")["tasks"])
            self.assertTrue(
                q("SELECT 1 FROM cases WHERE task='f' AND status='done'").fetchone()
            )


class Updates(unittest.IsolatedAsyncioTestCase):
    async def test_bad_update_is_acknowledged_payment_is_retried(self):
        async def broken(http, update):
            raise web.HTTPBadRequest(text="too long")

        with patch.object(main, "handle_update", broken):
            await main.safe_update(None, {"update_id": 1, "message": {}})

        async def outage(http, update):
            raise RuntimeError("db down")

        with patch.object(main, "handle_update", outage):
            await main.safe_update(None, {"update_id": 2, "message": {"text": "hi"}})
            with self.assertRaises(RuntimeError):
                await main.safe_update(
                    None, {"update_id": 3, "message": {"successful_payment": {"currency": "XTR"}}}
                )


class Giveaways(unittest.TestCase):
    def setUp(self):
        import giveaways

        self.g = giveaways
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(main, "DB", self.tmp.name + "/db"))
        self.enterContext(patch.dict(os.environ, {"DATABASE_URL": "", "HOOD_ID": "100", "TECH_ID": "200", "BOT_USERNAME": "HoodhqApp"}))
        main.setup()
        self.calls = []
        self.members = {1, 2, 3}

        async def telegram(http, method, **kw):
            self.calls.append((method, kw))
            if method in ("sendMessage", "sendPhoto"):
                return {"message_id": 77}
            if method == "getChatMember":
                return {"status": "member" if kw["user_id"] in self.members else "left"}
            return True

        self.enterContext(patch.object(main, "telegram", telegram))

    def click(self, uid, gid, username=""):
        import asyncio, bot_actions

        cq = {"id": f"cq{uid}", "data": "gw:" + gid, "from": {"id": uid, "username": username}}
        asyncio.run(bot_actions.handle(None, {"callback_query": cq}))
        return [kw["text"] for m, kw in self.calls if m == "answerCallbackQuery"][-1]

    def test_giveaway_flow(self):
        import asyncio

        with transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPForbidden):
                viewer.action(q, 1, "giveaway_create", {"title": "x", "prize": "y", "winners": 1, "hours": 1}, "t")
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 100, "giveaway_create", {"title": "x", "prize": "", "coins": 0, "winners": 1, "hours": 1}, "t")
            gid = viewer.action(q, 100, "giveaway_create", {"title": "50 USDT", "prize": "50 USDT", "coins": 300, "winners": 2, "hours": 24, "channel": "@hoodhqm"}, "t")["id"]
        asyncio.run(self.g.tick(None))
        sent = [kw for m, kw in self.calls if m == "sendPhoto"][0]
        self.assertEqual(sent["chat_id"], "@hoodhqm")
        self.assertTrue(sent["photo"].endswith("/art/giveaway-banner.jpg"))
        self.assertIn("50 USDT", sent["caption"])
        self.assertEqual(sent["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "gw:" + gid)
        # Subscribers join once; others are told to subscribe; banned users are refused.
        self.assertIn("Вы участвуете", self.click(1, gid, "one"))
        self.assertIn("уже участвуете", self.click(1, gid, "one"))
        self.assertIn("Подпишитесь", self.click(9, gid))
        self.assertIn("Вы участвуете", self.click(2, gid))
        with transaction(main.DB, True) as q:
            e.member(q, 3)
            q("UPDATE members SET banned='твинк' WHERE tg=3")
        self.assertIn("заблокирован", self.click(3, gid))
        asyncio.run(self.g.tick(None))
        self.assertTrue(any(m == "editMessageReplyMarkup" and "· 2" in kw["reply_markup"]["inline_keyboard"][0][0]["text"] for m, kw in self.calls))
        # Draw now: both subscribers win, get coins and a notice; the post shows winners.
        with transaction(main.DB, True) as q:
            viewer.action(q, 100, "giveaway_finish", {"id": gid}, "t")
        asyncio.run(self.g.tick(None))
        with transaction(main.DB, True) as q:
            g = q("SELECT status,result FROM giveaways WHERE id=?", (gid,)).fetchone()
            self.assertEqual(g[0], "done")
            self.assertEqual(sorted(g[1].split(",")), ["1", "2"])
            self.assertEqual(q("SELECT amount FROM ledger WHERE key=?", (f"giveaway:{gid}:1",)).fetchone()[0], 300)
            self.assertTrue(q("SELECT 1 FROM notices WHERE key=?", (f"gw-win:{gid}:2",)).fetchone())
            self.assertTrue(q("SELECT 1 FROM notices WHERE key LIKE ?", (f"gw-done:{gid}%",)).fetchone())
        final = [kw for m, kw in self.calls if m == "editMessageCaption"][-1]["caption"]
        self.assertIn("ПОБЕДИТЕЛИ", final)
        self.assertIn("@one", final)
        self.assertIn("завершён", self.click(1, gid, "one"))
        asyncio.run(self.g.tick(None))  # a second pass does not redraw
        with transaction(main.DB, True) as q:
            self.assertEqual(q("SELECT COUNT(*) FROM ledger WHERE key LIKE ?", (f"giveaway:{gid}:%",)).fetchone()[0], 2)

    def test_giveaway_kick_rule_cancel_and_channel_error(self):
        import asyncio

        with transaction(main.DB, True) as q:
            gid = self.g.create(q, 100, {"title": "Kick only", "prize": "NFT", "winners": 1, "hours": 2, "need_kick": True})
        asyncio.run(self.g.tick(None))
        self.assertIn("подключите Kick", self.click(1, gid))
        with transaction(main.DB, True) as q:
            self.g.cancel(q, 100, gid)
        asyncio.run(self.g.tick(None))
        with transaction(main.DB, True) as q:
            self.assertEqual(q("SELECT status FROM giveaways WHERE id=?", (gid,)).fetchone()[0], "cancelled")
        self.assertIn("отменён", [kw for m, kw in self.calls if m == "editMessageCaption"][-1]["caption"])

        async def refuse(http, method, **kw):
            raise RuntimeError("Bad Request: chat not found")

        with patch.object(main, "telegram", refuse), transaction(main.DB, True) as q:
            other = self.g.create(q, 100, {"title": "Broken", "prize": "x", "winners": 1, "hours": 1, "channel": "@nochannel"})
        with patch.object(main, "telegram", refuse):
            asyncio.run(self.g.tick(None))
        with transaction(main.DB, True) as q:
            row = q("SELECT status,result FROM giveaways WHERE id=?", (other,)).fetchone()
        self.assertEqual(row[0], "error")
        self.assertIn("chat not found", row[1])


class Loot(unittest.TestCase):
    def setUp(self):
        import loot

        self.l = loot
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(main, "DB", self.tmp.name + "/db"))
        self.enterContext(patch.dict(os.environ, {"DATABASE_URL": "", "HOOD_ID": "100", "TECH_ID": "200"}))
        main.setup()
        with transaction(main.DB, True) as q:
            for uid in (100, 1, 2):
                e.member(q, uid)
            e.entry(q, "seed", 1, 20000, 0, "Тест")
            q("INSERT INTO links VALUES(1,11,'one')")

    def test_tables(self):
        rows = self.l.table({}, "daily")
        self.assertEqual([r["coins"] for r in rows], [50, 100, 150, 200, 300, 500, 700, 1000])
        self.assertAlmostEqual(sum(r["chance"] for r in rows), 100, delta=0.01)
        tg = self.l.table({}, "tgcase")
        self.assertEqual([r["coins"] for r in tg][:3], [250, 500, 0])
        self.assertEqual(self.l.coins("500 баллов"), 500)
        self.assertEqual(self.l.coins("Мишка с росписью"), 0)
        with self.assertRaises(web.HTTPBadRequest):
            self.l.parse("без шанса")
        with transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPBadRequest):
                viewer.edit(q, 100, "settings", {"daily_items": "50 монет | abc"})
            viewer.edit(q, 100, "settings", {"daily_items": "10 монет | 1"})
            self.assertEqual(self.l.table(e.settings(q), "daily")[0]["coins"], 10)

    def test_daily_once_a_day_and_needs_kick(self):
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"daily_items": "77 монет | 1"})
            with self.assertRaises(web.HTTPBadRequest):
                self.l.open_case(q, 2, "daily", "daily-key-2")
            before = e.balance(q, 1)[0]
            cid, i = self.l.open_case(q, 1, "daily", "daily-key-1")
            self.assertEqual((i, e.balance(q, 1)[0]), (0, before + 77))
            self.assertEqual(e.get_case(q, cid)["status"], "done")
            # A retry with the same key is the same open, not a second prize.
            self.assertEqual(self.l.open_case(q, 1, "daily", "daily-key-1")[0], cid)
            with self.assertRaises(web.HTTPBadRequest):
                self.l.open_case(q, 1, "daily", "daily-key-3")
            self.assertGreater(self.l.daily_left(q, 1), 23 * 3600)
            q("UPDATE cases SET created=created-86401 WHERE id=?", (cid,))
            self.l.open_case(q, 1, "daily", "daily-key-4")

    def test_tgcase_paid_and_manual_prize(self):
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"tgcase_items": "Мишка с росписью | 5", "tgcase_price": 3000})
            self.assertIn("tgcase", viewer.dashboard(q, 1, "x")["products"])
            cid, _ = self.l.open_case(q, 1, "tgcase", "tg-key-1")
            c = e.get_case(q, cid)
            self.assertEqual((c["status"], c["detail"], c["price"]), ("inventory", "Мишка с росписью", 3000))
            self.assertEqual(e.balance(q, 1), (17000, 3000))
            # The prize waits in the inventory; moderators hear of it only when the viewer takes it out.
            self.assertFalse(q("SELECT 1 FROM notices WHERE key LIKE ?", ("order:" + cid + "%",)).fetchone())
            self.assertIn("инвентарь", q("SELECT body FROM notices WHERE key=?", ("inventory:" + cid,)).fetchone()[0])
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 100, "work", {"id": cid}, "test")
            with self.assertRaises(web.HTTPForbidden):
                viewer.action(q, 2, "use_item", {"id": cid}, "test")
            viewer.action(q, 1, "use_item", {"id": cid}, "test")
            self.assertEqual(e.get_case(q, cid)["status"], "waiting")
            self.assertTrue(q("SELECT 1 FROM notices WHERE key LIKE ?", ("order:" + cid + "%",)).fetchone())
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 1, "use_item", {"id": cid}, "test")
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 1, "cancel", {"id": cid}, "test")
            viewer.action(q, 100, "work", {"id": cid}, "test")
            viewer.action(q, 100, "deliver", {"id": cid}, "test")
            self.assertEqual(e.get_case(q, cid)["reason"], "Приз «Мишка с росписью» выдан")
            self.assertEqual(e.balance(q, 1), (17000, 0))
            viewer.edit(q, 100, "settings", {"tgcase_items": "500 баллов | 5"})
            self.l.open_case(q, 1, "tgcase", "tg-key-2")
            self.assertEqual(e.balance(q, 1), (14500, 0))

    def test_depcase_percent_prizes_go_to_inventory(self):
        rows = self.l.table({}, "depcase")
        self.assertEqual([r["label"] for r in rows], [f"+{p}% к депозиту" for p in range(20, 101, 10)])
        self.assertEqual({r["coins"] for r in rows}, {0})
        with transaction(main.DB, True) as q:
            self.assertNotIn("depcase", viewer.dashboard(q, 1, "x")["products"])
            with self.assertRaises(web.HTTPBadRequest):
                self.l.open_case(q, 1, "depcase", "dep-key-0")
            viewer.edit(q, 100, "settings", {"depcase_price": 2000})
            self.assertIn("depcase", viewer.dashboard(q, 1, "x")["products"])
            with self.assertRaises(web.HTTPBadRequest):
                e.take_order(q, 1, "depcase", "dep-order-1")
            cid, i = self.l.open_case(q, 1, "depcase", "dep-key-1")
            c = e.get_case(q, cid)
            self.assertEqual((c["status"], c["detail"]), ("inventory", rows[i]["label"]))
            self.assertEqual(e.balance(q, 1), (18000, 2000))
            cid2, _ = self.l.open_case(q, 1, "depcase", "dep-key-2")
            viewer.action(q, 1, "use_item", {"id": cid}, "test")
            viewer.action(q, 100, "work", {"id": cid}, "test")
            viewer.action(q, 100, "deliver", {"id": cid}, "test")
            self.assertEqual(e.get_case(q, cid)["reason"], f"Приз «{c['detail']}» выдан")
            # A ban closes what is still in the inventory.
            e.ban(q, 100, 1, "твинк")
            self.assertEqual(e.get_case(q, cid2)["status"], "cancelled")
            code = self.l.promo_create(q, 100, {"code": "DEP1", "kind": "depcase", "uses": 1})
            self.assertEqual(code, "DEP1")

    def test_promocase_only_by_code_mostly_coins(self):
        rows = self.l.table({}, "promocase")
        self.assertAlmostEqual(sum(r["chance"] for r in rows), 100, delta=0.01)
        self.assertGreaterEqual(sum(r["chance"] for r in rows if r["coins"]), 99)
        self.assertEqual([r["coins"] for r in rows][:4], [300, 500, 700, 1000])
        with transaction(main.DB, True) as q:
            self.assertNotIn("promocase", viewer.dashboard(q, 1, "x")["products"])
            with self.assertRaises(web.HTTPBadRequest):
                self.l.open_case(q, 1, "promocase", "pc-key-0")
            self.l.promo_create(q, 100, {"code": "HOOD1500", "kind": "promocase", "uses": 1500})
            before = e.balance(q, 1)[0]
            kind, (cid, i) = self.l.redeem(q, 1, "hood1500", "pc-key-1")
            c = e.get_case(q, cid)
            self.assertEqual((kind, c["title"], c["detail"]), ("promocase", "Промо-кейс", rows[i]["label"]))
            if rows[i]["coins"]:
                self.assertEqual((c["status"], e.balance(q, 1)[0]), ("done", before + rows[i]["coins"]))
            else:
                self.assertEqual(c["status"], "inventory")
            viewer.edit(q, 100, "settings", {"promocase_items": "Мишка в Telegram | 1"})
            self.l.promo_create(q, 100, {"code": "BEAR", "kind": "promocase", "uses": 1})
            _, (cid, _) = self.l.redeem(q, 1, "bear", "pc-key-2")
            self.assertEqual(e.get_case(q, cid)["status"], "inventory")

    def test_promo_batches_and_channel_labels(self):
        with transaction(main.DB, True) as q:
            self.assertEqual(self.l.promo_create(q, 100, {"code": "LOWAKE", "kind": "promocase", "uses": 500, "note": "Lowake"}), "LOWAKE")
            with self.assertRaises(web.HTTPBadRequest):
                self.l.promo_create(q, 100, {"code": "lowake", "kind": "promocase", "uses": 1})
            made = self.l.promo_create(q, 100, {"code": "MACAN", "kind": "promocase", "uses": 5, "count": 30, "note": "Macan"})
            self.assertEqual(len(set(made)), 30)
            self.assertTrue(all(c.startswith("MACAN") and len(c) == 10 for c in made))
            auto = self.l.promo_create(q, 100, {"kind": "daily", "uses": 1, "count": 3})
            self.assertTrue(all(len(c) == 6 for c in auto))
            rows = self.l.promo_list(q)
            self.assertEqual(len(rows), 34)
            self.assertEqual({r["note"] for r in rows}, {"Lowake", "Macan", ""})
            with self.assertRaises(web.HTTPBadRequest):
                self.l.promo_create(q, 100, {"kind": "daily", "uses": 1, "count": 1001})
            # Different codes from different channels work for the same viewer.
            self.l.redeem(q, 1, "lowake", "pb-key-0001")
            self.l.redeem(q, 1, made[0], "pb-key-0002")

    def test_coin_promo(self):
        with transaction(main.DB, True) as q:
            with self.assertRaises(web.HTTPBadRequest):
                self.l.promo_create(q, 100, {"code": "C0", "kind": "coins", "uses": 5})
            self.l.promo_create(q, 100, {"code": "COINS500", "kind": "coins", "uses": 1, "amount": 500, "note": "Cvs"})
            before = e.balance(q, 1)[0]
            self.assertEqual(viewer.action(q, 1, "promo", {"code": "coins500", "key": "cp-key-0001"}, "x"), {"kind": "coins", "coins": 500})
            self.assertEqual(e.balance(q, 1)[0], before + 500)
            # A retry is the same activation, not a second credit or an error.
            self.assertEqual(viewer.action(q, 1, "promo", {"code": "coins500", "key": "cp-key-0001"}, "x")["coins"], 500)
            self.assertEqual(e.balance(q, 1)[0], before + 500)
            with self.assertRaises(web.HTTPBadRequest):
                self.l.redeem(q, 2, "coins500", "cp-key-0002")
            self.assertEqual(self.l.promo_list(q)[0]["amount"], 500)

    def test_promo(self):
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"daily_items": "40 монет | 1"})
            with self.assertRaises(web.HTTPForbidden):
                self.l.promo_create(q, 1, {"code": "x", "kind": "daily", "uses": 1})
            code = self.l.promo_create(q, 100, {"code": "stream1", "kind": "daily", "uses": 1})
            self.assertEqual(code, "STREAM1")
            kind, (cid, _) = self.l.redeem(q, 1, "stream1", "promo-key-1")
            self.assertEqual((kind, e.get_case(q, cid)["kind"]), ("daily", "promo"))
            # A promo open does not use up the daily case.
            self.assertEqual(self.l.daily_left(q, 1), 0)
            with self.assertRaises(web.HTTPBadRequest):
                self.l.redeem(q, 1, "STREAM1", "promo-key-2")
            q("INSERT INTO links VALUES(2,22,'two')")
            with self.assertRaises(web.HTTPBadRequest) as err:
                self.l.redeem(q, 2, "STREAM1", "promo-key-3")
            self.assertIn("закончился", err.exception.text)
            self.assertEqual(self.l.promo_list(q)[0]["used"], 1)

    def test_manual_products(self):
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"tgprem6_price": 5000, "prefix_price": 1000, "unban_price": 800, "bear_price": 4000})
            products = viewer.dashboard(q, 1, "x")["products"]
            self.assertTrue({"tgprem", "prefix", "unban", "bear"} <= set(products))
            self.assertNotIn("vip", products)
            with self.assertRaises(web.HTTPBadRequest):
                e.take_order(q, 1, "tgprem", "prem-key-1", 3)
            cid = e.take_order(q, 1, "tgprem", "prem-key-2", 6)
            self.assertEqual(e.get_case(q, cid)["title"], "Telegram Premium на 6 мес.")
            with self.assertRaises(web.HTTPBadRequest):
                e.take_order(q, 1, "prefix", "prefix-key-1", option="")
            cid = e.take_order(q, 1, "prefix", "prefix-key-2", option="КОРОЛЬ")
            self.assertIn("«КОРОЛЬ»", e.get_case(q, cid)["title"])
            cid = e.take_order(q, 1, "unban", "unban-key-1", option="kick")
            self.assertEqual(e.get_case(q, cid)["title"], "Разбан в чате Kick")
            self.assertEqual(e.balance(q, 1), (20000 - 5000 - 1000 - 800, 6800))


class Donations(unittest.TestCase):
    def setUp(self):
        import donate

        self.d = donate
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(main, "DB", self.tmp.name + "/db"))
        self.enterContext(patch.dict(os.environ, {"DATABASE_URL": "", "HOOD_ID": "100", "TECH_ID": "200"}))
        main.setup()
        with transaction(main.DB, True) as q:
            for uid in (100, 1):
                e.member(q, uid)
            e.entry(q, "seed", 1, 5000, 0, "Тест")
            q("UPDATE members SET username='fan' WHERE tg=1")

    def test_flow(self):
        with transaction(main.DB, True) as q:
            self.assertNotIn("donate", viewer.dashboard(q, 1, "x")["products"])
            viewer.edit(q, 100, "settings", {"donate_price": 500})
            self.assertIn("donate", viewer.dashboard(q, 1, "x")["products"])
            with self.assertRaises(web.HTTPBadRequest):
                e.take_order(q, 1, "donate", "don-key-1", 100, option="мало")
            with self.assertRaises(web.HTTPBadRequest):
                e.take_order(q, 1, "donate", "don-key-2", 600, option="  ")
            cid = e.take_order(q, 1, "donate", "don-key-3", 1200, option="привет  стрим")
            c = e.get_case(q, cid)
            self.assertEqual((c["price"], c["detail"], c["status"]), (1200, "привет стрим", "waiting"))
            self.assertEqual(e.balance(q, 1), (3800, 1200))
            # Nothing on the overlay until a moderator approves; a wrong key gets nothing.
            key = self.d.overlay_key(q, 100)
            self.assertEqual(self.d.next_for_overlay(q, key), {})
            self.assertIsNone(self.d.next_for_overlay(q, "wrong"))
            with self.assertRaises(web.HTTPForbidden):
                self.d.approve(q, 1, cid)
            viewer.action(q, 100, "donate_ok", {"id": cid}, "x")
            self.assertEqual(e.balance(q, 1), (3800, 0))
            self.assertEqual(self.d.next_for_overlay(q, key), {"name": "@fan", "amount": 1200, "message": "привет стрим", "voice": True})
            self.assertEqual(self.d.next_for_overlay(q, key), {})
            # A new link kills the old one.
            fresh = self.d.overlay_key(q, 100, fresh=True)
            self.assertIsNone(self.d.next_for_overlay(q, key))
            self.d.test(q, 100)
            self.assertEqual(self.d.next_for_overlay(q, fresh)["amount"], 1000)

    def test_auto_and_refund(self):
        with transaction(main.DB, True) as q:
            viewer.edit(q, 100, "settings", {"donate_price": 500})
            cid = e.take_order(q, 1, "donate", "don-key-4", 500, option="верните")
            viewer.action(q, 1, "cancel", {"id": cid}, "x")
            self.assertEqual(e.balance(q, 1), (5000, 0))
            viewer.edit(q, 100, "settings", {"donate_auto": 1})
            cid = e.take_order(q, 1, "donate", "don-key-5", 700, option="сразу")
            self.assertEqual(e.get_case(q, cid)["status"], "done")
            key = self.d.overlay_key(q, 100)
            self.assertEqual(self.d.next_for_overlay(q, key)["message"], "сразу")


class GiveawayMinutes(unittest.TestCase):
    def test_minutes_and_groups(self):
        import giveaways

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(main, "DB", tmp.name + "/db"))
        self.enterContext(patch.dict(os.environ, {"DATABASE_URL": "", "HOOD_ID": "100", "BOT_USERNAME": "HoodhqApp"}))
        main.setup()
        with transaction(main.DB, True) as q:
            gid = giveaways.create(q, 100, {"title": "Быстрый", "prize": "NFT", "winners": 1, "minutes": 5, "channel": "-1001234567890"})
            ends, channel = q("SELECT ends,channel FROM giveaways WHERE id=?", (gid,)).fetchone()
            self.assertAlmostEqual(ends - e.now(), 300, delta=3)
            self.assertEqual(channel, "-1001234567890")
            giveaways.create(q, 100, {"title": "Группа", "prize": "NFT", "winners": 1, "minutes": 1, "channel": "@hood_chat"})
            with self.assertRaises(web.HTTPBadRequest):
                giveaways.create(q, 100, {"title": "x", "prize": "y", "winners": 1, "minutes": 0})
            g = e.rows(q, "SELECT * FROM giveaways WHERE id=?", (gid,))[0]
            self.assertIn("участие в этом чате", giveaways.post(g))


class Social(unittest.TestCase):
    def setUp(self):
        import social

        self.s = social
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(main, "DB", self.tmp.name + "/db"))
        self.enterContext(patch.dict(os.environ, {"DATABASE_URL": "", "HOOD_ID": "100", "TECH_ID": "200"}))
        main.setup()
        with transaction(main.DB, True) as q:
            for uid in (100, 1):
                e.member(q, uid)

    def test_friend_notice_and_mute(self):
        with transaction(main.DB, True) as q:
            e.member(q, 2, 1)
            key = "friend-new:1:2"
            self.assertTrue(q("SELECT 1 FROM notices WHERE key=?", (key,)).fetchone())
            self.assertTrue(self.s.allowed(q, key, 1))
            self.s.set_mute(q, 1, "friends", False)
            self.assertFalse(self.s.allowed(q, key, 1))
            # The stream start can't be switched off.
            self.assertTrue(self.s.allowed(q, "live:1:2:1", 1))
            self.s.set_mute(q, 1, "friends", True)
            self.assertTrue(self.s.allowed(q, key, 1))
            with self.assertRaises(web.HTTPBadRequest):
                self.s.set_mute(q, 1, "live", False)

    def test_achievement_claim(self):
        with transaction(main.DB, True) as q:
            a = {x["id"]: x for x in self.s.achievements(q, 1)}
            self.assertEqual((a["earned"]["have"], a["earned"]["claimed"]), (0, False))
            with self.assertRaises(web.HTTPBadRequest):
                self.s.claim(q, 1, "earned")
            e.entry(q, "big", 1, 100000, 0, "Тест")
            self.s.claim(q, 1, "earned")
            self.assertEqual(e.balance(q, 1)[0], 105000)
            with self.assertRaises(web.HTTPBadRequest):
                self.s.claim(q, 1, "earned")
            q("UPDATE members SET chat_msgs=999 WHERE tg=1")
            self.assertEqual({x["id"]: x for x in self.s.achievements(q, 1)}["messages"]["have"], 999)

    def test_news_and_new_task_broadcast(self):
        with transaction(main.DB, True) as q:
            viewer.action(q, 100, "news", {"text": "Завтра стрим в 20:00"}, "x")
            self.assertEqual(q("SELECT COUNT(*) FROM notices WHERE key LIKE 'news:%'").fetchone()[0], 2)
            with self.assertRaises(web.HTTPForbidden):
                viewer.action(q, 1, "news", {"text": "спам"}, "x")
            viewer.edit(q, 100, "save_task", {"kind": "screen", "period": "once", "title": "Скрин", "instruction": "Пришлите",
                                              "url": "", "reward": 50, "enabled": True, "target": ""})
            self.assertEqual(q("SELECT COUNT(*) FROM notices WHERE key LIKE 'task-new:%'").fetchone()[0], 2)


class Grants(unittest.TestCase):
    def test_moderator_grant(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(main, "DB", tmp.name + "/db"))
        self.enterContext(patch.dict(os.environ, {"DATABASE_URL": "", "HOOD_ID": "100", "ADMIN_IDS": "300"}))
        main.setup()
        with transaction(main.DB, True) as q:
            for uid in (100, 300, 1):
                e.member(q, uid)
            q("UPDATE members SET username='Viewer_One' WHERE tg=1")
            with self.assertRaises(web.HTTPForbidden):
                viewer.action(q, 1, "grant", {"who": "@viewer_one", "amount": 10}, "x")
            self.assertEqual(viewer.action(q, 300, "grant", {"who": "@viewer_one", "amount": 2000, "reason": ""}, "x")["tg"], 1)
            viewer.action(q, 300, "grant", {"who": "1", "amount": 500, "reason": "Конкурс"}, "x")
            self.assertEqual(e.balance(q, 1)[0], 2500)
            self.assertEqual(q("SELECT COUNT(*) FROM notices WHERE tg=1 AND key LIKE 'grant:%'").fetchone()[0], 2)
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 300, "grant", {"who": "@nobody_here", "amount": 5}, "x")
            with self.assertRaises(web.HTTPBadRequest):
                viewer.action(q, 300, "grant", {"who": "1", "amount": 0}, "x")
            self.assertEqual(len(viewer.dashboard(q, 300, "x")["admin"]["grants"]), 2)
