import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
import app


class Gate(unittest.TestCase):
    def setUp(self):
        self.keep = {k: os.environ.pop(k, None) for k in ("TC_ORDERS", "TC_REQUIRE_DB", "TURSO_URL")}

    def tearDown(self):
        for k, v in self.keep.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_default_is_on(self):
        self.assertFalse(app.orders_off())

    def test_wiped_disk_host_stays_off_without_database(self):
        os.environ["TC_REQUIRE_DB"] = "1"
        self.assertTrue(app.orders_off())

    def test_database_turns_it_on(self):
        os.environ["TC_REQUIRE_DB"] = "1"; os.environ["TURSO_URL"] = "libsql://x"
        self.assertFalse(app.orders_off())

    def test_explicit_off_wins(self):
        os.environ["TC_ORDERS"] = "off"; os.environ["TURSO_URL"] = "libsql://x"
        self.assertTrue(app.orders_off())


if __name__ == "__main__":
    unittest.main()
