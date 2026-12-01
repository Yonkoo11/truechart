"""Verdict rule tests (no network). Run: python3 -m unittest tests.test_verdict"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import verdict as v  # noqa: E402

F = lambda *c: {"flags": [{"code": x} for x in c]}


class Verdicts(unittest.TestCase):
    def test_solana(self):
        self.assertEqual(v.solana(F())[0], "Clear")
        self.assertEqual(v.solana(F("S_few"))[0], "Thin")
        self.assertEqual(v.solana(F("S_few", "S_auth"))[0], "Risky")  # risky outranks thin
        self.assertEqual(v.solana({"status": "not indexed by vendor yet", "flags": []}), (None, ""))
        self.assertEqual(v.solana(None), (None, ""))

    def test_near_never_clear(self):
        self.assertEqual(v.near(F())[0], "Unverified")
        self.assertEqual(v.near(F("N_mint", "N_upgrade", "N_conc"))[0], "Unverified")
        self.assertEqual(v.near(F("N_keys"))[0], "Risky")

    def test_chain_of(self):
        self.assertEqual(v.chain_of("AzHmsArsXu6LVjHeeBQTamYVnAV5Z18b5t6k2DoGpump"), "solana")
        self.assertEqual(v.chain_of("token.0xshitzu.near"), "near")
        for bad in ("", "hello", "A.near", "a/b.near", "0OIl" * 9):
            self.assertIsNone(v.chain_of(bad), bad)


if __name__ == "__main__":
    unittest.main()


class ChainOnly(unittest.TestCase):
    def test_no_flag_is_unverified_not_clear(self):
        w, _ = v.solana({"chain_only": True, "flags": []})
        self.assertEqual(w, "Unverified")

    def test_red_flag_still_risky(self):
        w, _ = v.solana({"chain_only": True, "flags": [{"code": "S_auth"}]})
        self.assertEqual(w, "Risky")
