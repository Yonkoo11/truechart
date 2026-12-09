"""Order and payment tests with simulated chain answers (no network, no key). Run: python3 -m unittest tests.test_orders -v"""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
os.environ["TC_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
import b58, orders, pay, trust  # noqa: E402

MINT = b58.new_reference()
PAYER = b58.new_reference()
CREATOR = PAYER
CHAIN = {"sigs": {}, "tx": {}}


def fake_rpc(method, params):
    if method == "getAccountInfo":
        return {"value": {"owner": trust.TOKEN_PROGRAMS[0], "lamports": 1}}
    if method == "getSignaturesForAddress":
        return [{"signature": s} for s in CHAIN["sigs"].get(params[0], [])]
    if method == "getTransaction":
        return CHAIN["tx"].get(params[0])
    raise AssertionError(method)


def tx(ref, usdc, err=None, recipient=pay.RECEIVER, when=None):
    bal = lambda amt: [{"owner": recipient, "mint": pay.USDC, "uiTokenAmount": {"amount": str(int(amt * 1e6))}}]
    return {"slot": 1, "blockTime": when if when is not None else int(time.time()) + 5, "meta": {"err": err, "preTokenBalances": bal(0), "postTokenBalances": bal(usdc)},
            "transaction": {"message": {"accountKeys": [{"pubkey": PAYER, "signer": True}, {"pubkey": ref, "signer": False}]}}}


class Orders(unittest.TestCase):
    def setUp(self):
        self._rpc, self._cr = trust.rpc, orders.creator_of
        trust.rpc, orders.creator_of = fake_rpc, lambda m: CREATOR
        CHAIN["sigs"].clear(); CHAIN["tx"].clear()

    def tearDown(self):
        trust.rpc, orders.creator_of = self._rpc, self._cr

    def order(self):
        return orders.create_order(MINT, {"twitter": "https://x.com/truechart"})

    def pay_order(self, o, sig, amount=11.0, **kw):
        CHAIN["sigs"].setdefault(o["reference"], []).append(sig)
        CHAIN["tx"][sig] = tx(o["reference"], amount, **kw)

    def test_stranger_cannot_overwrite_the_creators_profile(self):
        mint = b58.new_reference()
        with orders.db() as c:
            for oid, payer, cw, at, f in (("a1", PAYER, PAYER, 100, "creator"), ("a2", "Stranger1111", PAYER, 200, "stranger")):
                c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires,payer,creator_wallet,paid_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (oid, mint, oid, 1, '{"twitter":"%s"}' % f, "paid", 1, 2, payer, cw, at))
        p = orders.get_profile(mint)
        self.assertEqual(p["fields"]["twitter"], "creator")
        self.assertTrue(p["by_creator_wallet"])

    def test_stranger_profile_shows_when_creator_never_paid(self):
        mint = b58.new_reference()
        with orders.db() as c:
            c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires,payer,creator_wallet,paid_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      ("b1", mint, "b1", 1, '{"twitter":"s"}', "paid", 1, 2, "Stranger1111", PAYER, 200))
        p = orders.get_profile(mint)
        self.assertEqual(p["fields"]["twitter"], "s"); self.assertFalse(p["by_creator_wallet"])

    def test_open_orders_are_capped_and_only_scanned_expired_ones_are_deleted(self):
        old = orders.MAX_PENDING
        ins = "INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES(?,'m',?,1,'{}',?,1,2)"
        try:
            with orders.db() as c:
                c.execute("DELETE FROM orders WHERE status IN ('pending','expired')")  # earlier tests leave open orders in the shared database
                c.execute(ins, ("old-expired", "r2", "expired"))     # scanned and expired: delete
                c.execute(ins, ("swap-expired", "r3", "expired"))    # expired but has a swap: keep
                c.execute("UPDATE orders SET expires=? WHERE id='swap-expired'", (int(time.time()) - 2 * 86400,))  # a day stale, inside the 7-day swap grace
                c.execute("INSERT INTO swaps VALUES('swap-expired','dep','refund','{}','1','1',2,'x',1)")
                c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires,payer,paid_at) VALUES('paidold','m','r-paid',1,'{}','paid',1,2,'p',3)")
            orders.MAX_PENDING = 3
            for _ in range(3):   # the stale pending row has expired, so it must not use up the cap
                self.order()
            with orders.db() as c:
                has = lambda i: c.execute("SELECT 1 FROM orders WHERE id=?", (i,)).fetchone() is not None
                self.assertFalse(has("old-expired")); self.assertTrue(has("paidold")); self.assertTrue(has("swap-expired"))
            with self.assertRaises(orders.Bad):
                self.order()
        finally:
            orders.MAX_PENDING = old

    def test_creating_an_order_settles_or_expires_stale_unpaid_ones(self):
        ins = "INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES(?,?,?,?,?,'pending',1,2)"
        with orders.db() as c:
            c.execute("DELETE FROM orders WHERE status IN ('pending','expired')")
            c.execute(ins, ("s-unpaid", MINT, "ref-unpaid", 11000000, "{}"))
            c.execute(ins, ("s-paid", MINT, "ref-paid", 11000000, "{}"))
        CHAIN["sigs"]["ref-paid"] = ["sigS"]; CHAIN["tx"]["sigS"] = tx("ref-paid", 11.0, when=1)  # paid before it expired, never looked at since
        self.order()
        with orders.db() as c:
            st = lambda i: (c.execute("SELECT status FROM orders WHERE id=?", (i,)).fetchone() or {"status": "deleted"})["status"]
            self.assertIn(st("s-unpaid"), ("expired", "deleted"))  # complete scan found nothing: expired, and past a day old so already removed
            self.assertEqual(st("s-paid"), "paid")                # a payment made before expiry is found, not lost

    def test_sweep_skips_swap_orders_and_is_not_starved_by_stuck_rows(self):
        ins = "INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES(?,?,?,?,'{}','pending',1,2)"
        with orders.db() as c:
            c.execute("DELETE FROM orders WHERE status IN ('pending','expired')")
            c.execute("DELETE FROM swaps")
            for i in ("stuck1", "stuck2", "free"):
                c.execute(ins, (i, MINT, "ref-" + i, 11000000))
            c.execute(ins, ("withswap", MINT, "ref-withswap", 11000000))
            c.execute("UPDATE orders SET expires=? WHERE id='withswap'", (int(time.time()) - 2 * 86400,))   # 2 days past expiry: inside the 7-day grace
            c.execute("INSERT INTO swaps VALUES('withswap','dep-ws','refund','{}','1','1',2,'x',1)")
        real, seen = orders.check_order, []
        def flaky(oid):
            seen.append(oid)
            if oid.startswith("stuck"):
                raise RuntimeError("chain read failed")
            return real(oid)
        orders.check_order = flaky
        try:
            for _ in range(40):
                self.order()
        finally:
            orders.check_order = real
        self.assertNotIn("withswap", seen)    # an order with a swap is left alone until a week past expiry
        self.assertIn("free", seen)           # two stuck rows cannot block the rest forever

    def test_total_unpaid_rows_have_a_hard_ceiling(self):
        old, recent = orders.MAX_PENDING, int(time.time()) - 3600
        try:
            with orders.db() as c:
                c.execute("DELETE FROM orders WHERE status IN ('pending','expired')")
                c.execute("DELETE FROM swaps")
                for i in range(12):   # expired an hour ago: not live, not yet swept or deleted
                    c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES(?,?,?,1,'{}','pending',1,?)", ("h%d" % i, MINT, "rh%d" % i, recent))
            orders.MAX_PENDING = 1   # ceiling is 10 x this
            with self.assertRaises(orders.Bad):
                self.order()
        finally:
            orders.MAX_PENDING = old

    def test_swap_orders_a_week_past_expiry_are_reclaimed_and_do_not_lock_the_table(self):
        old, now = orders.MAX_PENDING, int(time.time())
        try:
            with orders.db() as c:
                c.execute("DELETE FROM orders WHERE status IN ('pending','expired')")
                c.execute("DELETE FROM swaps")
                for i in range(12):
                    c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES(?,?,?,1,'{}','expired',1,?)", ("w%d" % i, MINT, "rw%d" % i, now - 8 * 86400))
                    c.execute("INSERT INTO swaps VALUES(?,?,'refund','{}','1','1',2,'x',1)", ("w%d" % i, "dw%d" % i))
                c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES('young','m','ry',1,'{}','expired',1,?)", (now - 2 * 86400,))
                c.execute("INSERT INTO swaps VALUES('young','dy','refund','{}','1','1',2,'x',1)")
            orders.MAX_PENDING = 1
            self.order()   # must not be refused, and must reclaim the old swap rows
            with orders.db() as c:
                n = lambda t: c.execute("SELECT COUNT(*) AS n FROM %s" % t).fetchone()["n"]
                self.assertEqual(c.execute("SELECT COUNT(*) AS n FROM orders WHERE id LIKE 'w%'").fetchone()["n"], 0)
                self.assertEqual(c.execute("SELECT COUNT(*) AS n FROM swaps WHERE order_id LIKE 'w%'").fetchone()["n"], 0)
                self.assertIsNotNone(c.execute("SELECT 1 FROM swaps WHERE order_id='young'").fetchone())   # inside the grace window: kept
        finally:
            orders.MAX_PENDING = old

    def test_paid_order_settles_with_payer_and_creator_flag(self):
        o = self.order(); self.pay_order(o, "sigA")
        r = orders.check_order(o["id"])
        self.assertEqual((r["status"], r["payer"], r["signature"]), ("paid", PAYER, "sigA"))
        p = orders.get_profile(MINT)
        self.assertTrue(p["by_creator_wallet"]); self.assertEqual(p["set_by"], PAYER)

    def test_unpaid_stays_pending_and_hidden(self):
        o = self.order()
        self.assertEqual(orders.check_order(o["id"])["status"], "pending")
        self.assertIsNone(orders.get_profile(b58.new_reference()))

    def test_underpaid_is_not_accepted(self):
        o = self.order(); self.pay_order(o, "sigB", amount=10.99)
        self.assertEqual(orders.check_order(o["id"])["status"], "pending")

    def test_failed_transaction_is_not_accepted(self):
        o = self.order(); self.pay_order(o, "sigC", err={"InstructionError": 1})
        self.assertEqual(orders.check_order(o["id"])["status"], "pending")

    def test_payment_to_another_wallet_is_not_accepted(self):
        o = self.order(); self.pay_order(o, "sigD", recipient=b58.new_reference())
        self.assertEqual(orders.check_order(o["id"])["status"], "pending")

    def test_one_transaction_cannot_pay_two_orders(self):
        a, b = self.order(), self.order()
        self.pay_order(a, "sigE")
        CHAIN["sigs"][b["reference"]] = ["sigE"]  # attacker lists the same transaction under order b
        CHAIN["tx"]["sigE"]["transaction"]["message"]["accountKeys"].append({"pubkey": b["reference"], "signer": False})
        self.assertEqual(orders.check_order(a["id"])["status"], "paid")
        self.assertEqual(orders.check_order(b["id"])["status"], "pending")

    def test_expired_order_is_marked_expired(self):
        o = self.order()
        with orders.db() as c:
            c.execute("UPDATE orders SET expires=? WHERE id=?", (int(time.time()) - 1, o["id"]))
        self.assertEqual(orders.check_order(o["id"])["status"], "expired")

    def test_field_validation(self):
        bad = [{}, {"twitter": "http://x.com/a"}, {"twitter": "https://evil.com/a"}, {"website": "javascript:alert(1)"},
               {"description": "x" * 281}, {"nope": "x"}, {"telegram": "https://t.me/a"}]
        for f in bad:
            with self.assertRaises(orders.Bad, msg=str(f)):
                orders.clean_fields(f)
        self.assertEqual(orders.clean_fields({"description": "ok\x00text"})["description"], "ok text")

    def test_non_mint_rejected(self):
        trust.rpc = lambda m, p: {"value": {"owner": "11111111111111111111111111111111"}}
        with self.assertRaises(orders.Bad):
            orders.create_order(MINT, {"website": "https://a.io"})
        with self.assertRaises(orders.Bad):
            orders.create_order("not-an-address", {"website": "https://a.io"})

    def test_price_is_fixed_and_pay_url_has_reference(self):
        o = self.order()
        self.assertEqual(o["amount_usdc"], orders.PRICE_USDC)
        self.assertIn("reference=" + o["reference"], o["pay_url"]); self.assertIn("spl-token=" + pay.USDC, o["pay_url"])


if __name__ == "__main__":
    unittest.main()


class TokenProgramIds(unittest.TestCase):
    def test_token_2022_id_is_the_one_on_chain(self):
        # read on chain 2026-11-28 as the owner of the NOOB mint (pump.fun, Token-2022)
        from core import trust
        self.assertIn("TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb", trust.TOKEN_PROGRAMS)
        self.assertEqual(len(trust.TOKEN_PROGRAMS), 2)


class ScanBudget(unittest.TestCase):
    def test_full_stale_cache_does_not_starve_fresh_junk(self):
        from core import orders
        orders._REJECTED["o"] = {f"old{i}" for i in range(500)}
        fresh = [{"signature": f"new{i}", "err": None, "blockTime": 1} for i in range(100)]
        orig = (orders.trust.rpc, orders.pay.verify_usdc)
        orders.trust.rpc = lambda m, p: fresh
        orders.pay.verify_usdc = lambda *a, **k: {"ok": False, "why": "no"}
        try:
            row = {"id": "o", "reference": "r", "amount_micro": 1, "expires": 10**10}
            for _ in range(6):
                orders._LAST_SCAN.clear()
                orders._scan(None, row, pages=1)
            self.assertEqual(len(orders._REJECTED["o"]), 100)  # stale entries gone, all fresh junk cached
        finally:
            orders.trust.rpc, orders.pay.verify_usdc = orig
            orders._REJECTED.clear(); orders._LAST_SCAN.clear()


ZEC_ADDR = "t1Hsc1LR8yKnbbe3twRp88p6vFfC5t7DLbs"


class ZecRail(unittest.TestCase):
    """The swap service is faked; the delivery transaction is read through the same fake chain as the other tests."""
    def setUp(self):
        self._rpc, self._cr = trust.rpc, orders.creator_of
        self._q, self._s = orders.intents.quote, orders.intents.status
        trust.rpc, orders.creator_of = fake_rpc, lambda m: CREATOR
        CHAIN["sigs"].clear(); CHAIN["tx"].clear(); orders._LAST_SCAN.clear()
        self.calls = {"quote": 0}
        self.st = {"status": "PENDING_DEPOSIT", "swapDetails": {"destinationChainTxHashes": []}}
        self.dep = "t1" + b58.new_reference()[:33]

        def quote(amount, refund, recipient, deadline):
            self.calls["quote"] += 1
            return {"quote": {"depositAddress": self.dep, "amountIn": "1555000", "minAmountIn": "1540000", "deadline": "2030-01-01T00:00:00.000Z"}}
        orders.intents.quote, orders.intents.status = quote, lambda a: self.st

    def tearDown(self):
        trust.rpc, orders.creator_of = self._rpc, self._cr
        orders.intents.quote, orders.intents.status = self._q, self._s

    def order(self):
        return orders.create_order(MINT, {"twitter": "https://x.com/abc"})

    def test_start_is_once_and_extends_expiry(self):
        o = self.order()
        a = orders.start_zec(o["id"], ZEC_ADDR)
        b = orders.start_zec(o["id"], ZEC_ADDR)
        self.assertEqual(self.calls["quote"], 1)
        self.assertEqual(a["swap"]["deposit_address"], b["swap"]["deposit_address"])
        self.assertEqual(a["swap"]["send_zec"], "0.01555000")
        self.assertGreater(a["expires"], o["expires"])

    def test_open_swaps_have_their_own_ceiling_and_usdc_orders_still_work(self):
        old = orders.MAX_OPEN_SWAPS
        try:
            orders.MAX_OPEN_SWAPS = 2
            with orders.db() as c:
                c.execute("DELETE FROM swaps")
            for i in range(2):   # two swaps already open on unpaid orders (the fake service hands out one deposit address, so seed them directly)
                oid = self.order()["id"]
                with orders.db() as c:
                    c.execute("INSERT INTO swaps VALUES(?,?,'refund','{}','1','1',2,'PENDING_DEPOSIT',1)", (oid, "seed-dep-%d" % i))
            before = self.calls["quote"]
            third = self.order()                     # a plain USDC order is not blocked
            with self.assertRaises(orders.Bad):
                orders.start_zec(third["id"], ZEC_ADDR)
            self.assertEqual(self.calls["quote"], before)   # refused before the service was asked
        finally:
            orders.MAX_OPEN_SWAPS = old

    def test_expired_swaps_do_not_use_up_the_swap_ceiling(self):
        old = orders.MAX_OPEN_SWAPS
        try:
            orders.MAX_OPEN_SWAPS = 2
            with orders.db() as c:
                c.execute("DELETE FROM swaps")
                for i in range(3):   # three swaps on orders that expired an hour ago, waiting to be swept
                    c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES(?,?,?,1,'{}','pending',1,?)", ("e%d" % i, MINT, "re%d" % i, int(time.time()) - 3600))
                    c.execute("INSERT INTO swaps VALUES(?,?,'refund','{}','1','1',2,'PENDING_DEPOSIT',1)", ("e%d" % i, "de%d" % i))
            a = orders.start_zec(self.order()["id"], ZEC_ADDR)   # allowed: none of the three counts
            self.assertIsNotNone(a["swap"])
        finally:
            orders.MAX_OPEN_SWAPS = old

    def test_total_swap_rows_have_a_hard_ceiling_even_when_expired(self):
        old = orders.MAX_OPEN_SWAPS
        try:
            orders.MAX_OPEN_SWAPS = 1   # live cap 1, hard ceiling 10 rows in total
            with orders.db() as c:
                c.execute("DELETE FROM swaps")
                for i in range(10):   # expired an hour ago: not live, not yet swept (grace is a week)
                    c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires) VALUES(?,?,?,1,'{}','expired',1,?)", ("t%d" % i, MINT, "rt%d" % i, int(time.time()) - 3600))
                    c.execute("INSERT INTO swaps VALUES(?,?,'refund','{}','1','1',2,'x',1)", ("t%d" % i, "dt%d" % i))
            with self.assertRaises(orders.Bad):
                orders.start_zec(self.order()["id"], ZEC_ADDR)
        finally:
            orders.MAX_OPEN_SWAPS = old

    def test_swaps_on_paid_orders_never_count_toward_the_ceiling(self):
        old = orders.MAX_OPEN_SWAPS
        try:
            orders.MAX_OPEN_SWAPS = 1   # hard ceiling 10
            with orders.db() as c:
                c.execute("DELETE FROM swaps")
                for i in range(12):   # a year of successful ZEC payments: kept forever
                    c.execute("INSERT INTO orders(id,mint,reference,amount_micro,fields,status,created,expires,payer,paid_at) VALUES(?,?,?,1,'{}','paid',1,2,'p',3)", ("pd%d" % i, MINT, "rpd%d" % i))
                    c.execute("INSERT INTO swaps VALUES(?,?,'refund','{}','1','1',2,'DONE',1)", ("pd%d" % i, "dpd%d" % i))
            self.assertIsNotNone(orders.start_zec(self.order()["id"], ZEC_ADDR)["swap"])
        finally:
            orders.MAX_OPEN_SWAPS = old

    def test_bad_refund_address_never_reaches_the_service(self):
        o = self.order()
        orders.intents.quote = self._q  # real quote function: it must refuse before any network call
        with self.assertRaises(orders.Bad):
            orders.start_zec(o["id"], "not-an-address")

    def test_service_success_plus_chain_confirmation_settles(self):
        o = self.order(); orders.start_zec(o["id"], ZEC_ADDR)
        sig = "swapsig1"; CHAIN["tx"][sig] = tx("x", 11)
        self.st = {"status": "SUCCESS", "swapDetails": {"destinationChainTxHashes": [{"hash": sig}]}}
        r = orders.check_order(o["id"])
        self.assertEqual((r["status"], r["signature"], r["payer"]), ("paid", sig, None))

    def test_service_claim_without_chain_proof_does_not_settle(self):
        o = self.order(); orders.start_zec(o["id"], ZEC_ADDR)
        CHAIN["tx"]["liar"] = tx("x", 2)  # only 2 USDC actually arrived
        self.st = {"status": "SUCCESS", "swapDetails": {"destinationChainTxHashes": [{"hash": "liar"}]}}
        self.assertEqual(orders.check_order(o["id"])["status"], "pending")

    def test_delivery_cannot_pay_a_second_order(self):
        o1, o2 = self.order(), self.order()
        orders.start_zec(o1["id"], ZEC_ADDR); self.dep = "t1" + b58.new_reference()[:33]; orders.start_zec(o2["id"], ZEC_ADDR)
        CHAIN["tx"]["once"] = tx("x", 11)
        self.st = {"status": "SUCCESS", "swapDetails": {"destinationChainTxHashes": [{"hash": "once"}]}}
        self.assertEqual(orders.check_order(o1["id"])["status"], "paid")
        orders._LAST_SCAN.clear()
        self.assertEqual(orders.check_order(o2["id"])["status"], "pending")

    def test_refund_is_shown_not_paid(self):
        o = self.order(); orders.start_zec(o["id"], ZEC_ADDR)
        self.st = {"status": "REFUNDED", "swapDetails": {"destinationChainTxHashes": []}}
        r = orders.check_order(o["id"])
        self.assertEqual((r["status"], r["swap"]["state"]), ("pending", "REFUNDED"))

    def test_old_unrelated_payment_is_not_a_delivery(self):
        o = self.order(); orders.start_zec(o["id"], ZEC_ADDR)
        CHAIN["tx"]["old"] = tx("x", 11, when=int(time.time()) - 86400)  # a real 11 USDC payment, but from before this swap
        self.st = {"status": "SUCCESS", "swapDetails": {"destinationChainTxHashes": [{"hash": "old"}]}}
        self.assertEqual(orders.check_order(o["id"])["status"], "pending")
