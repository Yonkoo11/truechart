import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
import verdict, near_trust


class ReviewFixes(unittest.TestCase):
    def test_near_ids_with_double_or_edge_separators_are_not_accounts(self):
        for bad in ("a..near", "a.-near", ".a.near", "a.near.", "-ab.near", "a__b.near"):
            self.assertIsNone(near_trust.ACCOUNT.fullmatch(bad), bad)
            self.assertIsNone(verdict.chain_of(bad), bad)
        for ok in ("a.near", "v2.ref-finance.near", "my_acc-1.near"):
            self.assertIsNotNone(near_trust.ACCOUNT.fullmatch(ok), ok)
            self.assertEqual(verdict.chain_of(ok), "near", ok)

    def test_truncated_holder_list_is_unverified_not_clear(self):
        t = {"flags": [], "holders": {"holders_on_chain": 3000, "truncated": True, "top1_pct": 1, "top10_pct": 5}}
        self.assertEqual(verdict.solana(t)[0], "Unverified")

    def test_truncated_list_still_shows_a_real_red_flag(self):
        t = {"flags": [{"code": "S_auth"}], "holders": {"truncated": True}}
        self.assertEqual(verdict.solana(t)[0], "Risky")

    def test_complete_holder_list_can_still_be_clear(self):
        t = {"flags": [], "holders": {"holders_on_chain": 400, "truncated": False}}
        self.assertEqual(verdict.solana(t)[0], "Clear")


if __name__ == "__main__":
    unittest.main()
