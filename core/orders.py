"""Paid info updates: order store and payment check. One order = one $11 USDC payment tied to one fresh reference key.
Privacy: stores order id, mint, the update fields, reference, signature, payer wallet, times. No IP, email or account.
Price is fixed here; the env override exists only for the owner's live test."""
import calendar
import json
import os
import re
import sqlite3
import time
import uuid

import b58
import intents
import pay
import trust

PRICE_USDC = float(os.environ.get("TC_PRICE_USDC", "11"))
TTL = int(os.environ.get("TC_TTL", "3600"))  # seconds an order stays payable; tests may lengthen it
DB = os.environ.get("TC_DB", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "orders.db"))
MAX_OPEN_SWAPS = 1000  # swaps on orders that can still be paid; a separate budget so a full swap table cannot block USDC orders
SWAP_GRACE = 7 * 86400  # a swap order this long past expiry can no longer settle, so it can be swept and deleted
MAX_PENDING = 2000  # open unpaid orders across all visitors; the hosted free database has a small row budget
FIELDS = {"twitter": 120, "website": 200, "telegram": 120, "image": 300, "description": 280}
URL_FIELDS = {"twitter", "website", "telegram", "image"}
TWITTER = re.compile(r"^https://(x|twitter)\.com/[A-Za-z0-9_]{1,15}/?$")
TELEGRAM = re.compile(r"^https://t\.me/[A-Za-z0-9_]{3,64}/?$")


class Bad(ValueError):
    """Input the caller can fix; message is safe to show."""


class _Conn(sqlite3.Connection):
    def __exit__(self, *a):  # commit or roll back as usual, then really close (the stock context manager leaves it open)
        try:
            return super().__exit__(*a)
        finally:
            self.close()


def db():
    if os.environ.get("TURSO_URL"):  # hosted database: the host's own disk is wiped on restart
        import remote_db
        c = remote_db.Conn(os.environ["TURSO_URL"], os.environ.get("TURSO_TOKEN", ""))
    else:
        c = sqlite3.connect(DB, factory=_Conn)
        c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, mint TEXT NOT NULL, reference TEXT UNIQUE NOT NULL,
        amount_micro INTEGER NOT NULL, fields TEXT NOT NULL, status TEXT NOT NULL, created INTEGER NOT NULL, expires INTEGER NOT NULL,
        signature TEXT UNIQUE, payer TEXT, creator_wallet TEXT, paid_at INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS swaps(order_id TEXT PRIMARY KEY, deposit_address TEXT UNIQUE NOT NULL, refund_to TEXT NOT NULL,
        quote TEXT NOT NULL, send_zec TEXT NOT NULL, min_zec TEXT NOT NULL, deadline INTEGER NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL)""")
    return c


def clean_fields(raw):
    if not isinstance(raw, dict) or not raw:
        raise Bad("add at least one field to update")
    out = {}
    for k, v in raw.items():
        if k not in FIELDS:
            raise Bad(f"unknown field {k}")
        v = re.sub(r"[\x00-\x1f\x7f]", " ", str(v)).strip()
        if not v:
            continue
        if len(v) > FIELDS[k]:
            raise Bad(f"{k} is too long")
        if k in URL_FIELDS and not v.startswith("https://"):
            raise Bad(f"{k} must be an https link")
        if k == "twitter" and not TWITTER.match(v):
            raise Bad("twitter must look like https://x.com/name")
        if k == "telegram" and not TELEGRAM.match(v):
            raise Bad("telegram must look like https://t.me/name")
        out[k] = v
    if not out:
        raise Bad("add at least one field to update")
    return out


def check_mint(mint):
    if not b58.is_address(mint):
        raise Bad("that is not a Solana address")
    info = trust.rpc("getAccountInfo", [mint, {"encoding": "base64"}])["value"]
    if info is None or info["owner"] not in trust.TOKEN_PROGRAMS:
        raise Bad("that address is not a token mint")


def _sweep(now, n=2):
    """Look at the oldest unpaid orders nobody has opened for a day: a payment made before expiry settles, the rest are marked expired
    (and deleted a day later). Two per new order keeps the table bounded without a background job. Picked at random so rows that keep
    failing cannot starve the rest; orders with a swap are left alone until a week past expiry (after that nothing can settle them)."""
    with db() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM orders WHERE status='pending' AND expires < ? AND (expires < ? OR id NOT IN (SELECT order_id FROM swaps)) ORDER BY RANDOM() LIMIT ?", (now - 86400, now - SWAP_GRACE, n)).fetchall()]
    for i in ids:
        try:
            check_order(i)
        except Exception:
            pass  # a chain read failing must not stop a new order; the row is looked at again next time


def create_order(mint, fields):
    check_mint(mint)
    fields = clean_fields(fields)
    now = int(time.time())
    _sweep(now)
    o = {"id": uuid.uuid4().hex[:16], "mint": mint, "reference": b58.new_reference(), "amount_micro": round(PRICE_USDC * 10**6),
         "fields": fields, "status": "pending", "created": now, "expires": now + TTL}
    with db() as c:
        # only rows a complete chain scan already marked expired, with no swap attached; a stale "pending" row may hold a payment nobody has looked at yet
        c.execute("DELETE FROM swaps WHERE order_id IN (SELECT id FROM orders WHERE status='expired' AND expires < ?)", (now - SWAP_GRACE,))
        c.execute("DELETE FROM orders WHERE status='expired' AND expires < ? AND id NOT IN (SELECT order_id FROM swaps)", (now - 86400,))
        if c.execute("SELECT COUNT(*) AS n FROM orders WHERE status IN ('pending','expired') AND id NOT IN (SELECT order_id FROM swaps)").fetchone()["n"] >= 10 * MAX_PENDING:
            raise Bad("too many open orders right now, try again later")  # hard ceiling on unpaid rows, however old
        if c.execute("SELECT COUNT(*) AS n FROM orders WHERE status='pending' AND expires > ?", (now,)).fetchone()["n"] >= MAX_PENDING:
            raise Bad("too many open orders right now, try again later")
        c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES(?,?,?,?,?,?,?,?)",
                  (o["id"], mint, o["reference"], o["amount_micro"], json.dumps(fields), "pending", now, o["expires"]))
    return public(o)


def pay_url(o):
    q = f"amount={o['amount_micro'] / 10**6:g}&spl-token={pay.USDC}&reference={o['reference']}&label=TrueChart&message=Info%20update"
    return f"solana:{pay.RECEIVER}?{q}"


def public(o):
    o = dict(o)
    o["fields"] = o["fields"] if isinstance(o["fields"], dict) else json.loads(o["fields"])
    o["amount_usdc"] = o["amount_micro"] / 10**6
    o["pay_url"] = pay_url(o)
    o["recipient"] = pay.RECEIVER
    return {k: o.get(k) for k in ("id", "mint", "status", "fields", "amount_usdc", "reference", "pay_url", "recipient", "expires", "payer", "signature", "swap")}


def _swap_view(c, oid):
    r = c.execute("SELECT * FROM swaps WHERE order_id=?", (oid,)).fetchone()
    if r is None:
        return None
    return {"deposit_address": r["deposit_address"], "send_zec": r["send_zec"], "min_zec": r["min_zec"], "deadline": r["deadline"],
            "state": r["state"], "zcash_uri": f"zcash:{r['deposit_address']}?amount={r['send_zec']}"}


def start_zec(oid, refund_to):
    """Ask the swap service for an exact-USDC quote and keep its deposit address with the order. One swap per order."""
    with db() as c:
        row = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if row is None:
            raise Bad("order not found")
        if row["status"] != "pending" or time.time() > row["expires"]:
            raise Bad("this order is no longer payable")
        if c.execute("SELECT 1 FROM swaps WHERE order_id=?", (oid,)).fetchone():
            return {**public(dict(row)), "swap": _swap_view(c, oid)}
        if c.execute("SELECT COUNT(*) AS n FROM swaps s JOIN orders o ON o.id=s.order_id WHERE o.status!='paid'").fetchone()["n"] >= 10 * MAX_OPEN_SWAPS:
            raise Bad("too many ZEC payments in progress right now, pay with USDC or try again later")  # hard ceiling on unpaid swap rows, live or not (paid ones are kept for good and never count)
        if c.execute("SELECT COUNT(*) AS n FROM swaps s JOIN orders o ON o.id=s.order_id WHERE o.status='pending' AND o.expires > ?", (int(time.time()),)).fetchone()["n"] >= MAX_OPEN_SWAPS:
            raise Bad("too many ZEC payments in progress right now, pay with USDC or try again later")  # before the swap service is asked
        try:
            q = intents.quote(row["amount_micro"], (refund_to or "").strip(), pay.RECEIVER, time.time() + 3600)
        except intents.IntentsError as e:
            raise Bad(str(e))
        d = q["quote"]
        end = calendar.timegm(time.strptime(d["deadline"][:19], "%Y-%m-%dT%H:%M:%S"))
        c.execute("INSERT INTO swaps VALUES(?,?,?,?,?,?,?,?,?)", (oid, d["depositAddress"], refund_to.strip(), json.dumps(q),
                  f"{int(d['amountIn']) / 1e8:.8f}", f"{int(d['minAmountIn']) / 1e8:.8f}", end, "PENDING_DEPOSIT", int(time.time())))
        c.execute("UPDATE orders SET expires=? WHERE id=?", (max(row["expires"], end), oid))
        row = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        return {**public(dict(row)), "swap": _swap_view(c, oid)}


def _check_swap(c, row):
    """Settle from the swap service's word only after our own chain read of the USDC delivery confirms it."""
    sw = c.execute("SELECT * FROM swaps WHERE order_id=?", (row["id"],)).fetchone()
    key = "swap:" + row["id"]
    if sw is None or time.time() - _LAST_SCAN.get(key, 0) < MIN_GAP:
        return
    _LAST_SCAN[key] = time.time()
    try:
        st = intents.status(sw["deposit_address"])
    except intents.IntentsError:
        return
    if st.get("status") != sw["state"]:
        c.execute("UPDATE swaps SET state=? WHERE order_id=?", (st.get("status", sw["state"]), row["id"]))
    for h in intents.delivery_hashes(st):
        r = pay.verify_usdc(h, pay.RECEIVER, row["amount_micro"] / 10**6)
        # the delivery must have happened after this swap was created and before its deposit address went inactive,
        # so an older, unrelated USDC payment to our wallet can never be passed off as this order's delivery
        when = r.get("block_time") or 0
        if r["ok"] and not (sw["created"] <= when <= sw["deadline"] + 3600):
            continue
        try:
            if r["ok"] and _settle(c, row, h, None):
                return
        except sqlite3.IntegrityError:
            continue


def creator_of(mint):
    try:
        return (trust.vendor_token(mint)[0]["token"].get("creation") or {}).get("creator")
    except Exception:
        return None


def _settle(c, row, sig, payer):
    cur = c.execute("UPDATE orders SET status='paid',signature=?,payer=?,creator_wallet=?,paid_at=? WHERE id=? AND status='pending'",
                    (sig, payer, creator_of(row["mint"]), int(time.time()), row["id"]))
    return cur.rowcount == 1


_LAST_SCAN, _REJECTED, MAX_VERIFY, MIN_GAP = {}, {}, 20, 3.0  # _REJECTED: order id -> signatures already read and refused (at most 500 per order = the 5 pages a scan reads)


def _forget(oid):
    _LAST_SCAN.pop(oid, None)
    _LAST_SCAN.pop("swap:" + oid, None)
    _REJECTED.pop(oid, None)


def _prune(oid, seen):
    """Drop refused signatures that have left the scanned window, so the per-order cap never fills with stale entries.
    Also bound the number of orders tracked at all: past 2000, forget the least recently scanned."""
    if oid in _REJECTED:
        _REJECTED[oid] &= seen
    for old in sorted(_LAST_SCAN, key=_LAST_SCAN.get)[:max(0, len(_LAST_SCAN) - 2000)]:
        _forget(old)


def _scan(c, row, pages=5):
    """Look through every transaction that names the order's reference key (newest first, up to pages x 100), so junk
    transactions sent to the public reference cannot push the real payment out of view. Only payments made before
    the order expired count. Returns True only when the whole history was read (so "no payment" is a safe conclusion), which also lets a payment sent just before expiry settle on the next check."""
    if time.time() - _LAST_SCAN.get(row["id"], 0) < MIN_GAP:
        return False  # one chain scan per order every few seconds, however often the page is polled
    _LAST_SCAN[row["id"]] = time.time()
    before, checked, seen = None, 0, set()
    for _ in range(pages):
        opts = {"limit": 100, "commitment": "finalized", **({"before": before} if before else {})}
        sigs = trust.rpc("getSignaturesForAddress", [row["reference"], opts])
        seen.update(x["signature"] for x in sigs)
        for s in sigs:
            if s.get("err") is not None or (s.get("blockTime") or 0) > row["expires"]:
                continue
            if s["signature"] in _REJECTED.get(row["id"], ()):
                continue
            if checked >= MAX_VERIFY:
                return False  # cap chain reads per check; the next poll continues
            checked += 1
            r = pay.verify_usdc(s["signature"], pay.RECEIVER, row["amount_micro"] / 10**6, row["reference"])
            if not r["ok"] and r.get("why") != "transaction not found or not finalized yet":
                bad = _REJECTED.setdefault(row["id"], set())
                if len(bad) >= 500:  # full: make room by dropping an entry not seen in this scan (it has left the window)
                    bad.discard(next((x for x in bad if x not in seen), s["signature"]))
                bad.add(s["signature"])
            try:
                if r["ok"] and _settle(c, row, s["signature"], r["payer"]):
                    return True
            except sqlite3.IntegrityError:
                continue  # this transaction already paid another order: never reuse it
        if len(sigs) < 100:
            _prune(row["id"], seen)
            return True
        before = sigs[-1]["signature"]
    _prune(row["id"], seen)
    return False


def check_order(oid):
    with db() as c:
        row = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if row is None:
            raise Bad("order not found")
        if row["status"] == "pending":
            _check_swap(c, row)
            row = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if row["status"] == "pending":
            complete = _scan(c, row)
            row = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
            if row["status"] != "pending":
                _forget(oid)
            elif complete and time.time() > row["expires"]:
                _forget(oid)
                c.execute("UPDATE orders SET status='expired' WHERE id=?", (oid,))
                return public({**dict(row), "status": "expired"})
        row = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        return {**public(dict(row)), "swap": _swap_view(c, oid)}


def get_profile(mint):
    """Latest paid update by the creator wallet; if the creator never paid, the latest by anyone (flagged as not the creator)."""
    with db() as c:
        row = c.execute("SELECT * FROM orders WHERE mint=? AND status='paid' "
                        "ORDER BY (creator_wallet IS NOT NULL AND creator_wallet=payer) DESC, paid_at DESC LIMIT 1", (mint,)).fetchone()
    if row is None:
        return None
    return {"mint": mint, "fields": json.loads(row["fields"]), "paid_at": row["paid_at"], "set_by": row["payer"],
            "by_creator_wallet": bool(row["creator_wallet"]) and row["creator_wallet"] == row["payer"]}
