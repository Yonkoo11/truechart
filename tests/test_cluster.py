"""Cluster tests with faked chain answers (no network). Run: python3 -m unittest tests.test_cluster -v"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import cluster as cl  # noqa: E402


def tx(wallet, payer, pre, post, t=1000, err=None):
    return {"blockTime": t, "meta": {"err": err, "preBalances": [0, pre], "postBalances": [0, post]},
            "transaction": {"message": {"accountKeys": [{"pubkey": payer}, {"pubkey": wallet}],
                                        "instructions": [{"program": "system", "parsed": {"type": "transfer", "info": {"source": payer, "destination": wallet}}}]}}}


class Funder(unittest.TestCase):
    def test_first_receiving_tx_names_the_payer(self):
        self.assertEqual(cl.funder_from("w", [tx("w", "F", 0, 5, 7)]), ("F", 7))

    def test_fee_payer_is_not_the_funder(self):
        t = tx("w", "RELAYER", 0, 5, 7)
        t["transaction"]["message"]["instructions"][0]["parsed"]["info"]["source"] = "REAL"
        self.assertEqual(cl.funder_from("w", [t]), ("REAL", 7))

    def test_hop_account_in_same_tx_is_traced_to_the_root(self):
        t = tx("w", "ROOT", 0, 5, 7)
        t["transaction"]["message"]["instructions"] = [
            {"program": "system", "parsed": {"type": "transfer", "info": {"source": "ROOT", "destination": "HOP"}}},
            {"program": "system", "parsed": {"type": "transfer", "info": {"source": "HOP", "destination": "w"}}}]
        self.assertEqual(cl.funder_from("w", [t]), ("ROOT", 7))

    def test_ambiguous_sources_are_not_guessed(self):
        t = tx("w", "A", 0, 5, 7)
        t["transaction"]["message"]["instructions"].append({"program": "system", "parsed": {"type": "transfer", "info": {"source": "B", "destination": "w"}}})
        self.assertEqual(cl.funder_from("w", [t]), (None, None))

    def test_no_traceable_transfer_is_not_guessed(self):
        t = tx("w", "F", 0, 5, 7)
        t["transaction"]["message"]["instructions"] = []
        self.assertEqual(cl.funder_from("w", [t]), (None, None))

    def test_fresh_spamming_funder_is_not_exempt(self):
        day = [{"blockTime": 1000 + i} for i in range(1000)]
        def fake(method, params):
            return day if method == "getSignaturesForAddress" else {"data": [{"blockTime": 5000}]}
        old, cl.trust.rpc = cl.trust.rpc, fake
        try:
            self.assertFalse(cl.busy("F", 6000))  # funder created minutes before funding
        finally:
            cl.trust.rpc = old

    def test_old_busy_funder_is_exempt(self):
        day = [{"blockTime": 10**7 + i} for i in range(1000)]
        def fake(method, params):
            return day if method == "getSignaturesForAddress" else {"data": [{"blockTime": 1000}]}
        old, cl.trust.rpc = cl.trust.rpc, fake
        try:
            self.assertTrue(cl.busy("F", 10**7 + 500))
        finally:
            cl.trust.rpc = old

    def test_skips_failed_and_non_receiving(self):
        txs = [tx("w", "F", 0, 5, err={"x": 1}), tx("w", "G", 9, 4), tx("w", "H", 1, 6, 9)]
        self.assertEqual(cl.funder_from("w", txs), ("H", 9))

    def test_self_funded_or_nothing(self):
        self.assertEqual(cl.funder_from("w", [tx("w", "w", 0, 5)]), (None, None))
        self.assertEqual(cl.funder_from("w", []), (None, None))


class Clusters(unittest.TestCase):
    def run_it(self, funders, supply=1000, busy=False, amounts=None):
        top = [(f"w{i}", (amounts or [10] * 20)[i]) for i in range(len(funders))]
        m = {f"w{i}": funders[i] for i in range(len(funders))}
        return cl.clusters(top, supply, funder_of=lambda w: m[w], busy_of=lambda f: busy)

    def test_five_wallets_one_funder_within_seconds_is_flagged(self):
        r = self.run_it([("F", 100 + i) for i in range(5)] + [("A", 1), ("B", 2)])
        c = r["clusters"][0]
        self.assertEqual((c["wallets"], c["funded_within_s"], c["tight"]), (5, 4, True))
        self.assertTrue(cl.flag(c))

    def test_cluster_lists_its_member_wallets(self):
        r = self.run_it([("F", 100 + i) for i in range(5)] + [("A", 1), ("B", 2)])
        self.assertEqual(r["clusters"][0]["members"], ["w0", "w1", "w2", "w3", "w4"])

    def test_slow_funding_is_not_tight(self):
        r = self.run_it([("F", i * 5000) for i in range(6)])
        self.assertFalse(cl.flag(r["clusters"][0]))

    def test_busy_funder_is_reported_not_flagged(self):
        r = self.run_it([("F", 100)] * 6, busy=True)
        c = r["clusters"][0]
        self.assertTrue(c["funder_busy"]); self.assertFalse(cl.flag(c))

    def test_two_wallets_is_no_cluster(self):
        self.assertEqual(self.run_it([("F", 1), ("F", 2), ("G", 3)])["clusters"], [])

    def test_unreadable_wallet_is_counted_not_hidden(self):
        def f(w):
            if w == "w0":
                raise RuntimeError("rpc")
            return ("F", 1)
        r = cl.clusters([("w0", 1), ("w1", 1), ("w2", 1), ("w3", 1)], 100, funder_of=f, busy_of=lambda x: False)
        self.assertEqual((r["wallets_read"], r["of"], len(r["clusters"])), (3, 4, 1))

    def test_supply_share_math(self):
        r = self.run_it([("F", 1)] * 3, supply=1000, amounts=[50, 30, 20])
        self.assertEqual(r["clusters"][0]["supply_pct"], 10.0)
        self.assertTrue(cl.flag(r["clusters"][0]))  # 3 wallets but 10% of supply


if __name__ == "__main__":
    unittest.main()
