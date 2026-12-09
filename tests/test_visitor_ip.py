"""Visitor address used for rate limits. Run: python3 -m unittest tests.test_visitor_ip -v"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import app  # noqa: E402


class Fake:
    def __init__(self, xff, peer="10.0.0.5"):
        self.headers, self.client_address = ({"X-Forwarded-For": xff} if xff is not None else {}), (peer, 1)


class VisitorIp(unittest.TestCase):
    def setUp(self):
        self._t = app.TRUST_PROXY
        app.TRUST_PROXY = True

    def tearDown(self):
        app.TRUST_PROXY = self._t

    def ip(self, xff, peer="10.0.0.5"):
        return app.H._ip(Fake(xff, peer))

    def test_last_entry_is_the_visitor_and_earlier_ones_are_ignored(self):
        self.assertEqual(self.ip("1.2.3.4, 203.0.113.7"), "203.0.113.7")
        self.assertEqual(self.ip("9.9.9.9, 203.0.113.7"), "203.0.113.7")

    def test_a_last_entry_that_is_not_an_address_cannot_make_a_new_visitor(self):
        seen = {self.ip("junk-%d" % i) for i in range(50)}
        self.assertEqual(seen, {"10.0.0.5"})  # falls back to the real connection

    def test_empty_or_missing_header_falls_back_to_the_connection(self):
        for h in ("", ",", None):
            self.assertEqual(self.ip(h), "10.0.0.5", h)


if __name__ == "__main__":
    unittest.main()
