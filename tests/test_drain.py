import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
os.environ.setdefault("TC_DB", os.path.join(tempfile.mkdtemp(), "t.db"))  # importing app imports orders: never touch the real orders database
import app  # noqa: E402

M = "5R6VeJiU1FBh8kMQBd2MdpeC2hGTaRs1JrkLR2Gjpump"


class Drain(unittest.TestCase):
    def run_reads(self, liqs):
        seq, orig = list(liqs), app.trust.check
        app.trust.check = lambda a, r=None: {"vendor": {"liquidity_usd": seq.pop(0)}, "flags": [], "holders": {}}
        app._SEEN.clear()
        try:
            out = []
            for _ in liqs:
                app._CHECKS.clear()
                out.append(app.check_any(M).get("liq_prev"))
            return out
        finally:
            app.trust.check = orig

    def test_drop_over_40pct_is_noted(self):
        self.assertEqual(self.run_reads([16000.0, 2800.0])[1]["usd"], 16000.0)

    def test_small_change_is_not(self):
        self.assertEqual(self.run_reads([16000.0, 12000.0]), [None, None])

    def test_growth_resets_baseline(self):
        self.assertEqual(self.run_reads([5000.0, 20000.0, 15000.0]), [None, None, None])


if __name__ == "__main__":
    unittest.main()
