"""CoinGecko holder-trend tests (no network). Run: python3 -m unittest tests.test_cg_trend"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import coingecko as c  # noqa: E402


class Trend(unittest.TestCase):
    def test_collapse_inside_24h(self):
        pts = [["2026-12-04T01:00:00.000Z", 100], ["2026-12-04T02:00:00.000Z", 2000], ["2026-12-04T03:00:00.000Z", 23]]
        self.assertEqual(c.holders_trend(pts), {"now": 23, "peak": 2000, "drop_pct": 99})

    def test_old_points_ignored(self):
        pts = [["2026-12-01T01:00:00.000Z", 9000], ["2026-12-04T02:00:00.000Z", 20], ["2026-12-04T03:00:00.000Z", 23], ["2026-12-04T04:00:00.000Z", 24]]
        self.assertEqual(c.holders_trend(pts)["peak"], 24)

    def test_too_few_points(self):
        self.assertIsNone(c.holders_trend([["2026-12-04T01:00:00.000Z", 5]]))
        self.assertIsNone(c.holders_trend([]))

    def test_top_pool_uses_largest_pool_reserve(self):
        pools = [{"attributes": {"reserve_in_usd": "1400.5"}}, {"attributes": {"reserve_in_usd": "20"}}, {"attributes": {}}]
        self.assertEqual(c.top_pool_usd(pools), 1400.5)
        self.assertIsNone(c.top_pool_usd([]))
        self.assertIsNone(c.top_pool_usd(None))


if __name__ == "__main__":
    unittest.main()
