"""Executable-depth tests (no network). A pool type we cannot decode used to pass on the vendor's liquidity figure alone, so a coin whose pool
cannot absorb a small buy was marked Clear (found live 2026-12-03: three trending coins, $200 buy = ~100% price impact). Run: python3 -m unittest tests.test_depth"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import trust  # noqa: E402
import verdict as v  # noqa: E402

AUTH = {"mint_authority": None, "freeze_authority": None}
HOLD = {"top10_pct": 20, "holders_on_chain": 500}


def codes(exe):
    return [f["code"] for f in trust.flags(AUTH, HOLD, 0, 150000, None, None, exe)]


class Depth(unittest.TestCase):
    def test_deep_buy_impact_flags_thin(self):
        e = {"buy_sol": 0.5, "price_impact_pct": 99.9, "source": "jupiter quote"}
        self.assertEqual(codes(e), ["S_depth"])
        self.assertEqual(v.solana({"flags": [{"code": "S_depth"}]})[0], "Thin")

    def test_normal_pool_not_flagged(self):
        self.assertEqual(codes({"buy_sol": 0.5, "price_impact_pct": 3.2, "source": "jupiter quote"}), [])

    def test_other_sources_and_missing_quote_do_not_flag(self):
        self.assertEqual(codes({"buy_sol": 0.5, "price_impact_pct": 99.0, "source": "derived"}), [])  # bonding-curve estimate keeps its own path
        self.assertEqual(codes(None), [])  # quote unavailable: said by absence, never guessed

    def test_jup_depth_parses_and_survives_errors(self):
        trust._http = lambda url, headers=None, body=None: {"priceImpactPct": "0.4321", "outAmount": "5"}
        self.assertEqual(trust.jup_depth("MINT")["price_impact_pct"], 43.21)

        def boom(*a, **k):
            raise OSError("no route")
        trust._http = boom
        self.assertIsNone(trust.jup_depth("MINT"))


if __name__ == "__main__":
    unittest.main()
