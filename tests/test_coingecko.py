import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
import coingecko  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        coingecko._C.clear()
        os.environ["COINGECKO_API_KEY"] = "test"

    def test_parses_fields(self):
        coingecko._get = lambda p: ({"total_reserve_in_usd": "100.5", "volume_usd": {"h24": "7"}} if "/info" not in p else
                                    {"holders": {"count": 9}, "mint_authority": "no", "freeze_authority": None, "is_honeypot": "unknown"})
        r = coingecko.read("M")
        self.assertEqual((r["pool_usd"], r["volume24h"], r["holders"], r["mint_authority_none"], r["freeze_authority_none"]), (100.5, 7.0, 9, True, None))  # a missing authority value is unknown, not "none"

    def test_error_gives_none_and_no_key_gives_none(self):
        def boom(p):
            raise OSError
        coingecko._get = boom
        self.assertIsNone(coingecko.read("X"))
        del os.environ["COINGECKO_API_KEY"]
        self.assertIsNone(coingecko.read("Y"))


if __name__ == "__main__":
    unittest.main()
