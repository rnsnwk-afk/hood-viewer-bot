"""Twink hints: accounts that share a phone, a network, a platform ID or a payout address.

The app sends a random ID it keeps in the phone's storage (one per Telegram app, so every
account on that phone gets the same one) and a fingerprint of the phone; the server adds the
IP. Values are stored as keyed hashes, never in the clear. Moderators see the groups with a
likelihood and decide themselves: nothing is banned automatically.
"""

import hashlib
import hmac
import os
import re

import economy as e

# How much one shared signal says on its own; signals combine as 1 - prod(1 - w).
WEIGHT = {
    "dev": 0.9,  # same app storage: the same phone and Telegram app
    "account": 0.85,  # same account ID on a partner platform
    "wallet": 0.8,  # same payout address
    "fp": 0.35,  # same phone model and settings
    "ip": 0.3,  # same network
    "invite": 0.15,  # one invited the other; only strengthens other signals
}
# A value shared by this many accounts is a mobile carrier or a popular phone, not a twink.
CROWD = {"ip": 6, "fp": 5, "dev": 12, "account": 12, "wallet": 12}
SHOW = 30  # hide groups below this likelihood, %


def _key():
    return (os.getenv("BOT_TOKEN") or os.getenv("DATABASE_URL") or "hood").encode()


def digest(kind, value):
    return hmac.new(_key(), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()[:24]


def client_ip(headers):
    raw = headers.get("x-real-ip") or headers.get("x-forwarded-for", "").split(",")[0]
    raw = raw.strip()
    return raw if re.fullmatch(r"[0-9a-fA-F:.]{3,45}", raw) else ""


def record(q, uid, headers, info):
    """Remember this account's phone and network; called once per app launch."""
    if not isinstance(info, dict):
        info = {}
    found = []
    dev = str(info.get("dev", ""))
    if re.fullmatch(r"[A-Za-z0-9_-]{8,64}", dev):
        found.append(("dev", digest("dev", dev), ""))
    fp = str(info.get("fp", ""))[:2000]
    if len(fp) >= 20:
        label = " ".join(str(info.get("label", "")).split())[:80]
        found.append(("fp", digest("fp", fp), label))
    ip = client_ip(headers)
    if ip:
        found.append(("ip", digest("ip", ip), ""))
    t = e.now()
    for kind, value, label in found:
        q(
            """INSERT INTO devices VALUES(?,?,?,?,?,?,1) ON CONFLICT(tg,kind,value)
               DO UPDATE SET seen_last=excluded.seen_last,hits=devices.hits+1,label=excluded.label""",
            (uid, kind, value, label, t, t),
        )


def _shared(q):
    """(kind, label, [tg, ...]) for every value more than one account has."""
    out = []
    groups = {}
    for kind, value, tg, label in q(
        """SELECT kind,value,tg,label FROM devices WHERE value IN
           (SELECT value FROM devices GROUP BY kind,value HAVING COUNT(*)>1)"""
    ).fetchall():
        g = groups.setdefault((kind, value), [label, set()])
        g[0] = g[0] or label
        g[1].add(tg)
    out += [(k, lab, sorted(t)) for (k, _), (lab, t) in groups.items()]
    for field in ("account", "wallet"):
        groups = {}
        for task, value, tg in q(
            f"""SELECT COALESCE(task,''),{field},tg FROM cases WHERE {field}<>'' AND {field} IN
                (SELECT {field} FROM cases WHERE {field}<>'' GROUP BY {field} HAVING COUNT(DISTINCT tg)>1)"""
        ).fetchall():
            key = (task if field == "account" else "", value)
            groups.setdefault(key, set()).add(tg)
        titles = dict(q("SELECT id,title FROM tasks").fetchall())
        for (task, _), tgs in groups.items():
            if len(tgs) > 1:
                out.append((field, titles.get(task, ""), sorted(tgs)))
    return out


def _why(kind, label, size):
    if kind == "dev":
        return "один и тот же телефон"
    if kind == "fp":
        return "одинаковый телефон и настройки" + (f" ({label})" if label else "")
    if kind == "ip":
        return "один IP-адрес" + (f" (на нём {size} акк.)" if size > 2 else "")
    if kind == "account":
        return "одинаковый ID на площадке" + (f" {label}" if label else "")
    if kind == "wallet":
        return "одинаковый адрес выплаты"
    return "пригласил другого"


def find(q, include_ok=False):
    """Groups of likely twinks, most likely first."""
    pairs = {}
    for kind, label, tgs in _shared(q):
        if len(tgs) > CROWD[kind]:
            continue
        for i, a in enumerate(tgs):
            for b in tgs[i + 1 :]:
                pairs.setdefault((a, b), {})[kind] = _why(kind, label, len(tgs))
    staff = {int(x) for x in e.moderators() if str(x).isdigit()}
    inviters = dict(q("SELECT tg,inviter FROM members WHERE inviter IS NOT NULL").fetchall())
    scored = {}
    for (a, b), kinds in pairs.items():
        if a in staff or b in staff:
            continue
        if inviters.get(a) == b or inviters.get(b) == a:
            kinds["invite"] = "один пригласил другого"
        miss = 1.0
        for k in kinds:
            miss *= 1 - WEIGHT[k]
        pct = round(100 * (1 - miss))
        if pct >= SHOW:
            scored[(a, b)] = (pct, kinds)
    # Join pairs into groups: everyone linked to everyone else through some pair.
    parent = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in scored:
        parent[root(a)] = root(b)
    groups = {}
    for (a, b), (pct, kinds) in scored.items():
        g = groups.setdefault(root(a), {"members": set(), "pairs": []})
        g["members"] |= {a, b}
        g["pairs"].append({"a": a, "b": b, "pct": pct, "why": list(kinds.values())})
    ok = {r[0] for r in q("SELECT key FROM twins_ok").fetchall()}
    out = []
    for g in groups.values():
        key = ",".join(map(str, sorted(g["members"])))
        if key in ok and not include_ok:
            continue
        people = []
        for tg in sorted(g["members"]):
            m = q("SELECT username,banned FROM members WHERE tg=?", (tg,)).fetchone()
            kick = q("SELECT name FROM links WHERE tg=?", (tg,)).fetchone()
            people.append(
                {
                    "tg": tg,
                    "username": (m and m[0]) or "",
                    "banned": (m and m[1]) or "",
                    "kick": (kick and kick[0]) or "",
                    "balance": e.balance(q, tg)[0],
                    "earned": e.earned(q, tg),
                }
            )
        g["pairs"].sort(key=lambda p: -p["pct"])
        out.append(
            {
                "key": key,
                "pct": g["pairs"][0]["pct"],
                "people": people,
                "pairs": g["pairs"][:20],
                "earned": sum(p["earned"] for p in people),
            }
        )
    out.sort(key=lambda g: (-g["pct"], -g["earned"]))
    return out[:100]


def reasons(q, tg):
    """Twink hints for one account, for the order card."""
    found = []
    for g in find(q, include_ok=True):
        if any(p["tg"] == tg for p in g["people"]):
            for p in g["pairs"]:
                if tg in (p["a"], p["b"]):
                    other = p["b"] if p["a"] == tg else p["a"]
                    found.append({"tg": other, "why": f"{p['pct']}%: " + ", ".join(p["why"]), "banned": e.banned(q, other)})
    return found


def mark_ok(q, uid, key):
    e.authorize(e.moderator(uid))
    e.require(re.fullmatch(r"\d+(,\d+)+", str(key)) is not None, "Неверная группа")
    q("INSERT INTO twins_ok VALUES(?,?,?) ON CONFLICT(key) DO NOTHING", (key, uid, e.now()))
    e.note(q, uid, "twins_ok", key)
