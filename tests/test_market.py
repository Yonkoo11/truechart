import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
import market  # noqa: E402


class T(unittest.TestCase):
    def test_unknown_size_rejected(self):
        with self.assertRaises(ValueError):
            market.candles("So11111111111111111111111111111111111111112", "9x")

    def test_windows_defined_for_every_size(self):
        self.assertEqual(set(market.SPAN), {"1m", "5m", "15m", "1h", "4h"})


if __name__ == "__main__":
    unittest.main()
