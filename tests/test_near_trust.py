"""NEAR token check tests with a hand-built WebAssembly module and a faked RPC (no network). Run: python3 -m unittest tests.test_near_trust -v"""
import base64, os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import near_trust as nt  # noqa: E402


def wasm(names):
    body = bytes([len(names)])
    for n in names:
        body += bytes([len(n)]) + n.encode() + b"\x00\x00"  # kind 0 = function, index 0
    return b"\0asm\x01\0\0\0" + b"\x07" + bytes([len(body)]) + body


class Exports(unittest.TestCase):
    def test_reads_function_names(self):
        self.assertEqual(nt.wasm_exports(wasm(["ft_transfer", "mint", "upgrade"])), ["ft_transfer", "mint", "upgrade"])

    def test_not_wasm_raises(self):
        with self.assertRaises(ValueError):
            nt.wasm_exports(b"hello world")

    def test_no_export_section(self):
        self.assertEqual(nt.wasm_exports(b"\0asm\x01\0\0\0"), [])


class Check(unittest.TestCase):
    def setUp(self):
        self._q, self._h = nt.rpc_query, nt.holders
        nt.holders = lambda a: None  # no network in tests

    def tearDown(self):
        nt.rpc_query, nt.holders = self._q, self._h

    def fake(self, keys, names, code_hash="abc"):
        def q(p):
            t = p["request_type"]
            if t == "view_account":
                return {"code_hash": code_hash}
            if t == "view_access_key_list":
                return {"keys": [{"access_key": {"permission": k}} for k in keys]}
            return {"code_base64": base64.b64encode(wasm(names)).decode()}
        nt.rpc_query = q

    def test_clean_token_has_no_flags(self):
        self.fake([], ["ft_transfer", "ft_balance_of"])
        self.assertEqual(nt.check("a.near")["flags"], [])

    def test_full_key_flagged(self):
        self.fake(["FullAccess", {"FunctionCall": {}}], ["ft_transfer"])
        r = nt.check("a.near")
        self.assertEqual(([f["code"] for f in r["flags"]], r["full_access_keys"]), (["N_keys"], 1))

    def test_locked_keys_but_mint_and_upgrade_still_flagged(self):
        self.fake([], ["mint", "upgrade"])
        self.assertEqual([f["code"] for f in nt.check("a.near")["flags"]], ["N_mint", "N_upgrade"])

    def test_migrate_alone_is_not_an_upgrade_flag(self):
        self.fake([], ["ft_transfer", "migrate"])
        self.assertEqual(nt.check("a.near")["flags"], [])

    def test_missing_and_codeless_accounts(self):
        nt.rpc_query = lambda p: None
        self.assertEqual(nt.check("x.near")["status"], "no such account")
        self.fake([], [], code_hash="11111111111111111111111111111111")
        self.assertEqual(nt.check("x.near")["status"], "no contract deployed here")

    def test_concentration_flag_and_custodians_excluded(self):
        top = [{"account_id": "v2.ref-finance.near", "balance": "900"}, {"account_id": "a.near", "balance": "60"}, {"account_id": "b.near", "balance": "10"}]
        h = nt.holder_stats(top, 1000)
        self.assertEqual((h["top1_pct"], h["top10_pct"], h["ranked"]), (6.0, 7.0, 2))  # pool left out of ranking, kept in supply
        h = nt.holder_stats([{"account_id": "a.near", "balance": "600"}], 1000)
        self.fake([], ["ft_transfer"]); nt.holders = lambda a: h
        r = nt.check("t.near")
        self.assertEqual([f["code"] for f in r["flags"]], ["N_conc"])
        self.assertNotIn("holders", r["not_checked"])

    def test_impossible_numbers_mean_not_checked(self):
        top = [{"account_id": "a.near", "balance": "600"}, {"account_id": "b.near", "balance": "600"}]
        self.assertIsNone(nt.holder_stats(top, 1000))  # listed balances exceed supply
        self.assertIsNone(nt.holder_stats(top, 0))

    def test_custodian_share_is_reported_and_counts_toward_flag(self):
        top = [{"account_id": "v2.ref-finance.near", "balance": "800"}, {"account_id": "a.near", "balance": "10"}]
        h = nt.holder_stats(top, 1000)
        self.assertEqual(h["custodian_pct"], 80.0)
        self.fake([], ["ft_transfer"]); nt.holders = lambda a: h
        self.assertEqual([f["code"] for f in nt.check("t.near")["flags"]], ["N_conc"])

    def test_holder_source_down_is_said_not_guessed(self):
        self.fake([], ["ft_transfer"])
        r = nt.check("t.near")
        self.assertIn("holders", r["not_checked"]); self.assertIsNone(r["holders"])

    def test_result_states_what_was_not_checked(self):
        self.fake([], ["ft_transfer"])
        self.assertIn("holders", nt.check("a.near")["not_checked"])


if __name__ == "__main__":
    unittest.main()


class Cached(unittest.TestCase):
    def test_bad_id_rejected_and_good_id_cached(self):
        calls = []
        orig = nt.check
        nt.check = lambda a: calls.append(a) or {"account": a, "flags": []}
        try:
            for bad in ("", "A.near", "x" * 65, "a b.near", "a/../b"):
                with self.assertRaises(ValueError):
                    nt.cached_check(bad)
            nt.cached_check("tok.near"); nt.cached_check("tok.near")
            self.assertEqual(calls, ["tok.near"])
        finally:
            nt.check = orig; nt._CACHE.clear()
