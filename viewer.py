import hmac
import json
import os
import re
import secrets
from datetime import datetime
from urllib.parse import parse_qsl

from aiohttp import web

import economy as e
from storage import transaction


def live_channels(q):
    return e.rows(
        q,
        """SELECT c.slug,c.chat,s.title,s.started FROM channels c JOIN streams s ON s.channel=c.id
        WHERE c.enabled=1 AND s.ended IS NULL ORDER BY s.started DESC""",
    )


def dashboard(q, uid, bot):
    cfg = e.settings(q)
    kick = q("SELECT kick,name FROM links WHERE tg=?", (uid,)).fetchone()
    live = live_channels(q)
    peers = e.rows(
        q,
        """SELECT tg,ever_linked,qualified FROM members WHERE inviter=? ORDER BY tg""",
        (uid,),
    )
    for peer in peers:
        peer["total"] = e.earned(q, peer["tg"])
        peer["earned"] = int(
            q(
                "SELECT COALESCE(SUM(amount),0) FROM ledger WHERE tg=? AND key IN (?,?)",
                (uid, f"friend-case:{peer['tg']}:{uid}", f"friend-bonus:{peer['tg']}"),
            ).fetchone()[0]
        ) + int(
            q(
                "SELECT COALESCE(SUM(amount),0) FROM ledger WHERE tg=? AND key=?",
                (uid, f"friend-goal:{peer['tg']}"),
            ).fetchone()[0]
        )
    tasks = e.rows(
        q,
        "SELECT * FROM tasks WHERE archived=0 AND enabled=1 AND (gated=0 OR ?=1) ORDER BY title",
        (int(e.flag("registration_tasks")),),
    )
    today = datetime.now(e.MSK).date().isoformat()
    for t in tasks:
        t["dep_tiers"] = e.tiers(t["dep_tiers"])
        t["left"] = max(0, t["cap"] - e.task_done(q, t["id"])) if t["cap"] else None
        # The viewer's progress for the task's current period (today for daily).
        mine = q(
            "SELECT status FROM cases WHERE tg=? AND task=? AND period=?",
            (uid, t["id"], today if t["period"] == "daily" else "once"),
        ).fetchone()
        t["state"] = mine[0] if mine else None
    result = dict(
        role=e.role(uid),
        paused=e.paused(q),
        staff=e.staff(uid),
        support=e.support(uid),
        support_contacts=e.support_contacts(),
        cashcase_odds=e.cashcase_odds(cfg),
        loot={k: __import__("loot").table(cfg, k) for k in ("daily", "tgcase", "depcase", "promocase")},
        daily_left=__import__("loot").daily_left(q, uid),
        achievements=__import__("social").achievements(q, uid),
        muted=sorted(__import__("social").muted(q, uid)),
        notice_types=__import__("social").TYPES,
        name=kick[1] if kick else "",
        notify=bool(q("SELECT notify FROM members WHERE tg=?", (uid,)).fetchone()[0]),
        balance=e.balance(q, uid),
        history=e.rows(
            q,
            "SELECT amount,hold,reason,status,ref,created FROM ledger WHERE tg=? ORDER BY created DESC,key DESC",
            (uid,),
        ),
        tasks=tasks,
        live=live,
        cases=e.rows(
            q,
            "SELECT id,title,status,kind,created,price,task,detail,period FROM cases WHERE tg=? ORDER BY created DESC",
            (uid,),
        ),
        peers=peers,
        invite=f"https://t.me/{bot}?start=r_{uid}",
        settings=cfg,
        products=[k for k in e.PRODUCTS if e.product_on(cfg, k)],
    )
    result["banned"] = e.banned(q, uid)
    result["test_prize_cents"] = int(
        q(
            "SELECT COALESCE(SUM(cents),0) FROM test_prizes WHERE tg=?", (uid,)
        ).fetchone()[0]
    )
    if e.role(uid) == "prices":
        # Price editors see only the price form, no claims, audit or bans.
        result["admin"] = dict(prices_only=True)
    elif e.role(uid) != "viewer":
        result["admin"] = dict(
            exchange_verified=bool(
                q("SELECT 1 FROM exchange_check WHERE checked IS NOT NULL").fetchone()
            ),
            tasks=[
                dict(t, dep_tiers=e.tiers(t["dep_tiers"]))
                for t in e.rows(q, "SELECT * FROM tasks WHERE archived=0 ORDER BY title")
            ],
            channels=e.rows(q, "SELECT * FROM channels ORDER BY slug"),
            cases=e.rows(
                q,
                "SELECT c.id,c.title,c.status,c.tg,c.kind,c.created,t.closed FROM cases c LEFT JOIN tickets t ON t.ref=c.id ORDER BY c.created DESC",
            ),
            audit=e.rows(q, "SELECT * FROM audit ORDER BY created DESC LIMIT 150"),
            giveaways=__import__("giveaways").listing(q),
            promos=__import__("loot").promo_list(q),
            grants=e.rows(
                q,
                "SELECT l.tg,l.amount,l.reason,l.created,m.username FROM ledger l LEFT JOIN members m ON m.tg=l.tg "
                "WHERE l.key LIKE ? ORDER BY l.created DESC LIMIT 15",
                ("grant:%",),
            ),
            donations=e.rows(
                q,
                "SELECT c.id,c.tg,c.price,c.detail,c.created,m.username FROM cases c LEFT JOIN members m ON m.tg=c.tg "
                "WHERE c.kind='donate' AND c.status IN ('waiting','working') ORDER BY c.created",
            ),
            overlay_key=e.settings(q).get("overlay_key", "") if e.role(uid) == "hood" else "",
            bans=e.rows(
                q, "SELECT tg,banned FROM members WHERE banned<>'' ORDER BY tg"
            ),
            errors=e.rows(
                q,
                "SELECT key,error FROM notices WHERE error<>'' ORDER BY created DESC LIMIT 100",
            ),
        )
    return result


def details(q, uid, cid):
    c = e.visible(q, uid, cid)
    if c["proof"]:
        c["proof"] = q("SELECT src FROM media WHERE id=?", (c["proof"],)).fetchone()[0]
    c["messages"] = e.rows(
        q,
        "SELECT sender,body,created,image FROM messages WHERE ref=? ORDER BY created,id",
        (cid,),
    )
    t = q("SELECT closed FROM tickets WHERE ref=?", (cid,)).fetchone()
    c["ticket"] = None if not t else bool(t[0])
    if e.moderator(uid):
        import twins

        c["matches"] = e.matches(q, c) + twins.reasons(q, c["tg"])
        c["owner_name"] = e.who(q, c["tg"])
        c["owner_banned"] = e.banned(q, c["tg"])
    ask = c["task"] and q("SELECT ask_id FROM tasks WHERE id=?", (c["task"],)).fetchone()
    c["ask_id"] = bool(ask and ask[0])
    return c


def edit(q, uid, a, d):
    e.authorize(
        e.role(uid) == "hood"
        or (e.role(uid) == "prices" and a == "settings" and set(d) <= set(e.PRICES))
    )
    if e.role(uid) == "prices":
        e.note(q, uid, "prices", json.dumps(d, ensure_ascii=False))
    if a == "settings":
        before = {k for k in e.PRODUCTS if e.product_on(e.settings(q), k)}
        for key, value in d.items():
            if key in e.NUMERIC:
                e.integer(value)
            elif key in ("banner_link", "contact"):
                e.link(value)
            elif key in ("tgcase_items", "daily_items", "depcase_items", "promocase_items"):
                import loot

                e.require(isinstance(value, str) and loot.parse(value), "Добавьте хотя бы один приз")
            elif key == "cashcase_prizes":
                e.require(isinstance(value, str), "Выигрыши: числа через пробел")
                value = " ".join(f"{c / 100:g}" for c in e.parse_prizes(value))
            elif key == "banner":
                if value:
                    media_id = e.photo(q, value)
                    q("DELETE FROM media WHERE id=?", (media_id,))
            else:
                raise web.HTTPBadRequest(text="Неизвестная настройка")
            q(
                "INSERT INTO settings VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )
        cfg = e.settings(q)
        import social

        for k in [k for k in e.PRODUCTS if e.product_on(cfg, k)]:
            if k not in before and k != "stars":
                social.broadcast(q, f"product-new:{k}:{e.now()}", f"🛍 Новинка в магазине: {e.PRODUCTS[k]}")
        e.require(cfg.get("cashcase_rtp", 0) <= 100, "RTP не больше 100%")
        e.require(sum(e.bonus_chances(cfg).values()) <= 100, "Сумма шансов бонусок больше 100%")
        listed = e.parse_prizes(cfg.get("cashcase_prizes", ""))
        if listed:
            avg = e.case_cost_cents(cfg) * cfg.get("cashcase_rtp", 0) / 100
            e.require(
                avg >= listed[0],
                f"Средний выигрыш {avg / 100:g} $ меньше минимального приза {listed[0] / 100:g} $: "
                "поднимите стоимость кейса или RTP",
            )
        e.require(
            cfg.get("cashcase_min_cents", 0) <= cfg.get("cashcase_max_cents", 0),
            "Минимальный выигрыш больше максимального",
        )
        e.require(
            cfg.get("goal_case_min", 0) <= cfg.get("goal_case_max", 0),
            "Проверьте границы кейса за цель друга",
        )
        e.require(
            cfg.get("case_min", 0) <= cfg.get("case_max", 0), "Проверьте границы кейса"
        )
        for (friend,) in q(
            "SELECT tg FROM members WHERE inviter IS NOT NULL AND case_kick IS NOT NULL"
        ).fetchall():
            e.referrals(q, friend)
        for (friend,) in q("SELECT tg FROM members WHERE inviter IS NOT NULL").fetchall():
            e.friend_goal(q, friend)
    elif a == "save_task":
        kind = d["kind"]
        e.require(
            kind in ("telegram", "follow", "partner", "screen")
            and d["period"] in ("once", "daily")
        )
        tid = d.get("id") or e.token()
        target = str(d.get("target", "")).strip()
        if kind == "follow":
            e.require(
                target.isdigit()
                and q(
                    "SELECT 1 FROM channels WHERE id=? AND enabled=1", (int(target),)
                ).fetchone(),
                "Добавьте канал Kick в список и укажите его ID",
            )
        if kind == "telegram":
            e.require(
                re.fullmatch(r"@[A-Za-z0-9_]+|-100\d+", target), "Укажите @канал или ID"
            )
        if kind == "partner":
            e.require(
                re.fullmatch(r"https://t.me/[A-Za-z0-9_]+", d["url"]),
                "Укажите ссылку на бота",
            )
        gated_screen = kind == "screen" and bool(d.get("gated"))
        given = d.get("dep_tiers") or {}
        e.require(isinstance(given, dict), "Проверьте уровни депозитов")
        table = {str(t): e.integer(given.get(str(t)) or 0) for t in e.DEP_TIERS}
        dep_tiers = json.dumps(table) if any(table.values()) else ""
        promo = str(d.get("promo", "")).strip()
        e.require(
            re.fullmatch(r"[\w-]{0,40}", promo),
            "Промокод: буквы, цифры, дефис, до 40 знаков",
        )
        q(
            """INSERT INTO tasks(id,title,instruction,url,kind,target,reward,period,enabled,archived,gated,ask_id,promo,dep_tiers,cap)
             VALUES(?,?,?,?,?,?,?,?,?,0,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
             kind=excluded.kind,period=excluded.period,title=excluded.title,instruction=excluded.instruction,url=excluded.url,reward=excluded.reward,target=excluded.target,enabled=excluded.enabled,gated=excluded.gated,ask_id=excluded.ask_id,promo=excluded.promo,dep_tiers=excluded.dep_tiers,cap=excluded.cap""",
            (
                tid,
                e.text(d["title"], 100),
                e.text(d["instruction"]),
                e.link(d["url"]),
                kind,
                target,
                e.integer(d["reward"]),
                d["period"],
                int(bool(d["enabled"])),
                int(bool(d.get("gated"))),
                # Only screenshot tasks are reviewed by hand, so only they can ask for an ID.
                int(bool(d.get("ask_id")) and kind == "screen"),
                promo,
                # Deposits only make sense for a project reviewed by screenshot.
                dep_tiers if gated_screen else "",
                e.integer(d.get("cap") or 0),
            ),
        )
        if not d.get("id") and d["enabled"] and (not d.get("gated") or e.flag("registration_tasks")):
            import social

            social.broadcast(q, "task-new:" + tid, f"📋 Новое задание: {e.text(d['title'], 100)} · +{d['reward']} монет")
        q(
            "UPDATE cases SET kind=?,proof='',reason='',status='started' WHERE task=? AND kind<>? AND kind<>'deposit' AND status IN ('started','rejected')",
            (kind, tid, kind),
        )
        q(
            "DELETE FROM partner_codes WHERE case_id IN (SELECT id FROM cases WHERE task=? AND kind<>'partner')",
            (tid,),
        )
    elif a == "delete_task":
        q("UPDATE tasks SET archived=1,enabled=0 WHERE id=?", (d["id"],))
    elif a == "channel":
        cid = int(d["id"])
        e.require(cid > 0 and re.fullmatch(r"[a-z0-9_-]+", d["slug"]))
        q(
            """INSERT INTO channels VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET slug=excluded.slug,enabled=excluded.enabled,
             reward_id=excluded.reward_id, chat=excluded.chat,exchange=excluded.exchange""",
            (
                cid,
                d["slug"],
                int(bool(d["enabled"])),
                str(d.get("reward_id", "")).strip(),
                e.integer(d["chat"]),
                e.integer(d["exchange"]),
            ),
        )
        if d["exchange"]:
            # Apply the first configured rate to captured exchanges with no earlier rate.
            q(
                "UPDATE exchange_terms SET amount=? WHERE channel=? AND amount=0",
                (d["exchange"], cid),
            )
            if cid == 67350895:
                q(
                    """INSERT INTO exchange_terms SELECT redemption_id,?,? FROM kick_redemptions r WHERE
                     NOT EXISTS(SELECT 1 FROM exchange_terms t WHERE t.redemption=r.redemption_id) ON CONFLICT DO NOTHING""",
                    (d["exchange"], cid),
                )
            for uid2, kick in q(
                "SELECT DISTINCT telegram_id,kick_id FROM kick_redemptions WHERE telegram_id IS NOT NULL"
            ).fetchall():
                e.exchanges(q, uid2, kick)
    e.note(q, uid, a, str(d.get("id", "")))


def action(q, uid, a, d, bot):
    if a == "state":
        return dashboard(q, uid, bot)
    if a == "message_image":
        e.visible(q, uid, d["id"])
        image = q(
            "SELECT m.src FROM messages s JOIN media m ON s.image=m.id WHERE s.ref=? AND m.id=?",
            (d["id"], d["image"]),
        ).fetchone()
        if not image:
            raise web.HTTPNotFound()
        return {"src": image[0]}
    if a == "card":
        return details(q, uid, d["id"])
    if a in ("twins", "twins_ok"):
        import twins

        e.authorize(e.moderator(uid))
        if a == "twins_ok":
            twins.mark_ok(q, uid, d["key"])
        return {"groups": twins.find(q)}
    if a in ("settings", "save_task", "delete_task", "channel"):
        edit(q, uid, a, d)
    elif a in ("giveaway_create", "giveaway_finish", "giveaway_cancel"):
        import giveaways

        if a == "giveaway_create":
            return {"id": giveaways.create(q, uid, d)}
        (giveaways.finish_now if a == "giveaway_finish" else giveaways.cancel)(q, uid, d["id"])
    elif a == "notify":
        q("UPDATE members SET notify=? WHERE tg=?", (int(bool(d["on"])), uid))
    elif a == "unlink":
        q("DELETE FROM links WHERE tg=?", (uid,))
        q("DELETE FROM attempts WHERE tg=?", (uid,))
    elif a == "open_case":
        import loot

        cid, i = loot.open_case(q, uid, d["kind"], d["key"])
        return {"id": cid, "prize": i}
    elif a == "pause":
        e.set_paused(q, uid, bool(d.get("on")), d.get("reason", ""))
    elif a == "use_item":
        import loot

        loot.use_item(q, uid, d["id"])
    elif a == "promo":
        import loot

        kind, (cid, i) = loot.redeem(q, uid, d["code"], d["key"])
        if kind == "coins":
            return {"kind": "coins", "coins": i}
        return {"id": cid, "prize": i, "kind": kind}
    elif a == "grant":
        return {"tg": e.grant(q, uid, d.get("who"), d.get("amount"), d.get("reason"))}
    elif a in ("mute", "claim", "news"):
        import social

        if a == "mute":
            social.set_mute(q, uid, d["kind"], bool(d["on"]))
        elif a == "claim":
            social.claim(q, uid, d["id"])
        else:
            e.authorize(e.role(uid) == "hood")
            body = e.text(d["text"], 1000)
            e.require(body.strip(), "Напишите текст новости")
            social.broadcast(q, "news:" + e.token(), "📰 " + body)
            e.note(q, uid, "news", body[:100])
    elif a in ("donate_ok", "donate_test", "overlay_key"):
        import donate

        if a == "donate_ok":
            donate.approve(q, uid, d["id"])
        elif a == "donate_test":
            donate.test(q, uid)
        else:
            return {"key": donate.overlay_key(q, uid, bool(d.get("fresh")))}
    elif a in ("promo_create", "promo_delete"):
        import loot

        if a == "promo_create":
            made = loot.promo_create(q, uid, d)
            return {"codes": made if isinstance(made, list) else [made]}
        loot.promo_delete(q, uid, d["id"])
    elif a == "order":
        cid = e.take_order(q, uid, d["kind"], d["key"], d.get("nominal"), d.get("wallet"), d.get("option"))
        if d["kind"] != "cashcase":
            return {"id": cid}
        # The roulette needs the prize up front; "" means the bonus dropped.
        return {"id": cid, "prize": e.get_case(q, cid)["detail"]}
    elif a == "wallet":
        c = e.visible(q, uid, d["id"])
        e.authorize(c["tg"] == uid)
        e.require(
            c["kind"] == "bonus" and c["status"] in ("waiting", "working"),
            "Адрес уже не изменить",
        )
        q("UPDATE cases SET wallet=? WHERE id=?", (e.wallet(d["wallet"]), c["id"]))
    elif a == "begin":
        t, c = e.task_case(q, uid, d["task"])
        result = {"id": c["id"]}
        if t["kind"] == "partner" and c["status"] == "started":
            q(
                "INSERT INTO partner_codes VALUES(?,?) ON CONFLICT DO NOTHING",
                (e.token() + e.token(), c["id"]),
            )
            result["url"] = (
                t["url"]
                + "?start="
                + q(
                    "SELECT code FROM partner_codes WHERE case_id=?", (c["id"],)
                ).fetchone()[0]
            )
        if t["kind"] == "follow" and c["status"] == "started":
            e.require(
                q(
                    "SELECT 1 FROM links l JOIN follows f ON f.kick=l.kick WHERE l.tg=? AND f.channel=?",
                    (uid, int(t["target"])),
                ).fetchone(),
                "Kick ещё не прислал фоллоу. Если вы подписались раньше — отпишитесь, подпишитесь снова "
                "с подключённого аккаунта и через минуту нажмите «Проверить»",
            )
            if t["period"] == "daily":
                e.require(
                    q(
                        "SELECT 1 FROM links l JOIN follow_days f ON f.kick=l.kick WHERE l.tg=? AND f.channel=? AND f.day=?",
                        (uid, int(t["target"]), c["period"]),
                    ).fetchone(),
                    "Сегодня событие фоллоу ещё не получено",
                )
            e.complete(q, c)
        return result
    elif a == "submit":
        c = e.visible(q, uid, d["id"])
        e.authorize(c["tg"] == uid)
        e.require(c["kind"] == "screen" and c["status"] in ("started", "rejected"))
        task = q(
            "SELECT enabled,archived,gated,ask_id FROM tasks WHERE id=?", (c["task"],)
        ).fetchone()
        e.require(
            task
            and task[0]
            and not task[1]
            and (not task[2] or e.flag("registration_tasks")),
            "Задание отключено",
        )
        account = ""
        if task[3]:
            account = str(d.get("account", "")).strip()
            e.require(
                re.fullmatch(r"[\w.@+-]{1,64}", account),
                "Укажите ID аккаунта: буквы, цифры, точки или дефисы, без пробелов",
            )
        proof = e.photo(q, d["image"])
        q(
            "UPDATE cases SET proof=?,account=?,status='review' WHERE id=?",
            (proof, account, c["id"]),
        )
        e.notify_mods(
            q,
            "review:" + proof,
            "Скриншот на проверку · "
            + c["title"]
            + (f"\nID аккаунта: {account}" if account else ""),
            c["id"],
        )
    elif a == "review":
        e.authorize(e.moderator(uid))
        c = e.get_case(q, d["id"])
        e.require(
            c["kind"] == "screen" and c["status"] == "review", "Заявка уже обработана"
        )
        if d["accept"]:
            e.complete(q, c)
            reason = "Задание принято"
        else:
            reason = e.text(d["reason"])
            q(
                "UPDATE cases SET status='rejected',reason=? WHERE id=?",
                (reason, c["id"]),
            )
        e.notify(q, "result:" + c["proof"], c["tg"], reason, c["id"])
        e.note(q, uid, "review", c["id"])
    elif a in ("cancel", "work", "deliver", "fail"):
        c = e.visible(q, uid, d["id"])
        e.require(c["kind"] in ("bonus", "cashcase", "usdt", "tgcase", "depcase", "daily", "promo", "donate", *e.MANUAL))
        if a == "cancel":
            e.authorize(uid == c["tg"])
            e.require(c["kind"] not in ("cashcase", "tgcase", "depcase", "daily", "promo"), "Кейс уже открыт, выигрыш определён")
            e.require(c["status"] == "waiting", "Заявка уже в работе")
            e.settle(q, c, False, "Отменено зрителем")
        else:
            e.authorize(e.moderator(uid))
            if a == "work":
                e.require(
                    q(
                        "UPDATE cases SET status='working' WHERE id=? AND status='waiting'",
                        (c["id"],),
                    ).rowcount
                )
            elif c["kind"] == "usdt":
                # After approval the payout belongs to xRocket; only refuse before it.
                e.require(
                    a == "fail" and c["status"] == "waiting",
                    "Выплата уже передана в xRocket",
                )
                e.settle(q, c, False, e.text(d["reason"]))
            else:
                e.require(c["status"] == "working")
                reason = "Выдано" if a == "deliver" else e.text(d["reason"])
                if a == "deliver" and c["kind"] == "bonus":
                    try:
                        rate = float(str(d.get("rate", "")).replace(",", "."))
                    except ValueError:
                        rate = 0
                    e.require(1 <= rate <= 1000, "Укажите курс USDT в рублях, например 87.28")
                    plus, rub, usdt = e.bonus_payout(c, e.integer(d["result"]), rate)
                    if rub:
                        reason = (
                            f"Плюс {plus:g} ₽ · ваши 50% = {rub:g} ₽ ≈ {usdt:.2f} USDT "
                            f"по курсу {rate:g}. Мы свяжемся с вами для выплаты"
                        )
                    else:
                        reason = "Бонуска не дала плюса · выплаты нет"
                    q(
                        "INSERT INTO settings VALUES('usdt_rub',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                        (json.dumps(rate),),
                    )
                if a == "deliver" and c["kind"] == "donate":
                    import donate

                    reason = "Показан на стриме"
                    donate.enqueue(q, c)
                if a == "deliver" and c["kind"] in ("tgcase", "depcase", "daily", "promo"):
                    reason = f"Приз «{c['detail']}» выдан"
                if a == "deliver" and c["kind"] == "cashcase":
                    reason = f"Выигрыш {int(c['detail']) / 100:.2f} USDT выдан"
                e.settle(q, c, a == "deliver", reason)
        e.note(q, uid, a, c["id"])
    elif a == "deposit":
        return {
            "id": e.submit_deposit(
                q, uid, d["task"], d["amount"], d["image"], d["key"]
            )
        }
    elif a == "review_deposit":
        e.authorize(e.moderator(uid))
        c = e.get_case(q, d["id"])
        if d["accept"]:
            e.review_deposit(q, c, True, d["amount"])
        else:
            e.review_deposit(q, c, False, reason=e.text(d["reason"]))
        e.note(q, uid, "review_deposit", c["id"])
    elif a in ("ban", "unban"):
        e.authorize(e.moderator(uid))
        target = d["tg"]
        if type(target) is str and target.strip().isdigit():
            target = int(target)
        if a == "ban":
            e.ban(q, uid, target, d["reason"])
        else:
            e.unban(q, uid, target)
    elif a == "message":
        image = e.photo(q, d["image"]) if d.get("image") else ""
        e.add_message(q, uid, d["id"], d.get("body", ""), image)
    elif a == "bot_reply":
        c = e.visible(q, uid, d["id"])
        e.authorize(uid == c["tg"] or e.support(uid))
        q(
            "INSERT INTO bot_context VALUES(?,?) ON CONFLICT(tg) DO UPDATE SET ref=excluded.ref",
            (uid, c["id"]),
        )
    elif a == "close":
        e.authorize(e.support(uid))
        q("UPDATE tickets SET closed=1 WHERE ref=?", (d["id"],))
        e.note(q, uid, "close", d["id"])
    else:
        raise web.HTTPBadRequest(text="Неизвестное действие")
    return {}


async def endpoint(request):
    import main

    uid = main.identity(request)
    body = await request.json()
    a = body.get("action", "state")
    d = body.get("data", {})
    if a == "activity":
        with transaction(main.DB) as q:
            return web.json_response(
                {"live": live_channels(q), "balance": e.balance(q, uid)}
            )
    signed = dict(parse_qsl(main.init_data(request))).get(
        "start_param", ""
    )
    ref = int(signed[2:]) if re.fullmatch(r"r_\d{1,16}", signed) else None
    try:
        try:
            name = json.loads(dict(parse_qsl(main.init_data(request)))["user"]).get("username") or ""
        except (ValueError, KeyError, AttributeError):
            name = ""
        name = name if re.fullmatch(r"[A-Za-z0-9_]{4,32}", name) else ""
        with transaction(main.DB, write=True) as q:
            e.member(q, uid, ref)
            q("UPDATE members SET username=? WHERE tg=? AND username<>?", (name, uid, name))
            if a == "state" and d.get("device"):
                import twins

                twins.record(q, uid, request.headers, d["device"])
            reason = e.banned(q, uid)
            if reason and a not in ("state", "card", "message", "message_image"):
                raise web.HTTPForbidden(text="Аккаунт заблокирован: " + reason)
            if e.paused(q) and not e.staff(uid) and a not in ("state", "card"):
                raise web.HTTPServiceUnavailable(text="Бот на технических работах. Скоро вернёмся")
            if a == "verify_tg":
                t, c = e.task_case(q, uid, d["task"])
                e.require(t["kind"] == "telegram")
                target = t["target"]
            else:
                result = action(q, uid, a, d, request.app["bot_name"])
                if a.startswith("giveaway_"):
                    pass
                elif a != "order" or d["kind"] != "stars":
                    return web.json_response(result)
                else:
                    invoice = e.get_case(q, result["id"])
        if a.startswith("giveaway_"):
            # Post, finish or cancel right away instead of waiting for the background worker.
            import giveaways

            try:
                await giveaways.tick(request.app["http"])
            except Exception as ex:  # the worker retries; the admin still gets its answer
                print("giveaways:", type(ex).__name__, ex, flush=True)
            return web.json_response(result)
        if a == "verify_tg":
            try:
                member = await main.telegram(
                    request.app["http"], "getChatMember", chat_id=target, user_id=uid
                )
            except RuntimeError as ex:
                print("verify_tg:", target, ex, flush=True)
                why = str(ex).lower()
                if "participant" in why or "user not found" in why:
                    raise web.HTTPBadRequest(text="Подписка не подтверждена") from ex
                raise web.HTTPBadRequest(
                    text="Не получилось проверить подписку: бот не видит этот канал. "
                    "Мы уже разбираемся, попробуйте позже"
                ) from ex
            e.require(
                member["status"] in ("member", "administrator", "creator")
                or member.get("is_member"),
                "Подписка не подтверждена",
            )
            with transaction(main.DB, write=True) as q:
                current, case = e.task_case(q, uid, d["task"])
                e.require(current["target"] == target and case["id"] == c["id"])
                e.complete(q, case)
            return web.json_response({"id": c["id"]})
        url = await main.telegram(
            request.app["http"],
            "createInvoiceLink",
            title="Монеты Hood",
            description=f"{invoice['detail']} монет",
            payload=invoice["id"],
            provider_token="",
            currency="XTR",
            prices=[{"label": "Монеты", "amount": invoice["price"]}],
        )
        return web.json_response({"url": url, "id": invoice["id"]})
    except (ValueError, TypeError, KeyError) as ex:
        raise web.HTTPBadRequest(text="Проверьте поля формы") from ex


async def partner(request):
    import main

    data = await request.json()
    with transaction(main.DB, write=True) as q:
        row = q(
            "SELECT case_id FROM partner_codes WHERE code=?",
            (str(data.get("code", "")),),
        ).fetchone()
        if not row:
            raise web.HTTPForbidden()
        c = e.get_case(q, row[0])
        keys = json.loads(os.getenv("PARTNER_KEYS", "{}"))
        secret = keys.get(c["task"], "")
        e.authorize(
            secret
            and hmac.compare_digest(
                request.headers.get("Authorization", ""), "Bearer " + secret
            )
        )
        e.require(data.get("telegram_id") == c["tg"] and c["kind"] == "partner")
        _, current = e.task_case(q, c["tg"], c["task"])
        e.require(current["id"] == c["id"])
        e.complete(q, c)
    return web.json_response({"ok": True})
