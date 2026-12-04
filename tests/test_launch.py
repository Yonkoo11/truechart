import io, json, os, sys, threading, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import market  # noqa: E402
import app  # noqa: E402


class T(unittest.TestCase):
    def test_same_cold_chart_makes_one_vendor_call(self):
        calls = []

        def fake(req, timeout=0):
            calls.append(1)
            time.sleep(0.2)
            return io.BytesIO(json.dumps({"oclhv": [{"time": 1, "open": 1, "high": 2, "low": 1, "close": 2, "volume": 3}]}).encode())
        market.urllib.request.urlopen = fake
        os.environ["SOLANATRACKER_API_KEY"] = "x"
        market._C.clear()
        ts = [threading.Thread(target=market.candles, args=("M" * 40, "5m")) for _ in range(20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(calls), 1)

    def test_fresh_cap_blocks_after_limit_then_recovers(self):
        app.FRESH.clear()
        app.FRESH_MAX = 3
        app.FRESH_PER_IP = 99
        app._IPFRESH.clear()
        self.assertEqual([app.fresh_ok() for _ in range(5)], [True, True, True, False, False])
        app.FRESH.clear()
        self.assertTrue(app.fresh_ok())

    def test_one_visitor_cannot_use_the_whole_budget(self):
        app.FRESH.clear(); app._IPFRESH.clear()
        app.FRESH_MAX, app.FRESH_PER_IP = 40, 2
        self.assertEqual([app.fresh_ok("a") for _ in range(3)], [True, True, False])
        self.assertTrue(app.fresh_ok("b"))

    def test_full_limit_table_forgets_only_expired_visitors(self):
        class Fake(app.H):
            def __init__(s): s.client_address = ("1.2.3.4", 1); s.headers = {}
        now = time.time()
        app.HITS.clear()
        for i in range(20001):
            app.HITS[("old%d" % i, True)] = [now - 99999]
        app.HITS[("busy", True)] = [now] * 500
        Fake()._limited(True)  # triggers eviction of expired entries only
        self.assertIn(("busy", True), app.HITS)
        self.assertLess(len(app.HITS), 5)

    def test_full_table_of_live_visitors_evicts_oldest_and_still_serves_new(self):
        class Fake(app.H):
            def __init__(s): s.client_address = ("9.9.9.9", 1); s.headers = {}
        now = time.time()
        app.HITS.clear()
        for i in range(20001):
            app.HITS[("v%d" % i, True)] = [now - 10 - i * 0.001]
        self.assertFalse(Fake()._limited(True))  # new visitor is served, not refused
        self.assertLessEqual(len(app.HITS), 20000)

    def test_ipv6_counts_by_prefix(self):
        class Fake(app.H):
            def __init__(s, ip): s.client_address = (ip, 1); s.headers = {}
        self.assertEqual(Fake("2001:db8:1:2:aaaa::1")._ip(), Fake("2001:db8:1:2:bbbb::9")._ip())
        self.assertNotEqual(Fake("2001:db8:1:2::1")._ip(), Fake("2001:db8:1:3::1")._ip())
        self.assertEqual(Fake("2001:db8::1")._ip(), Fake("2001:0db8:0:0:ffff::7")._ip())  # compressed and full spellings of one /64
        self.assertEqual(Fake("::ffff:1.2.3.4")._ip(), "1.2.3.4")
        self.assertEqual(Fake("fe80::1%eth0")._ip(), Fake("fe80::2")._ip())
        self.assertEqual(Fake("not-an-ip")._ip(), "not-an-ip")

    def test_uncached_chart_fetches_are_capped_per_visitor_and_globally(self):
        g, gip = app.deque(), app.defaultdict(app.deque)
        self.assertEqual([app.fresh_ok("a", g, gip, 5, 2) for _ in range(3)], [True, True, False])
        self.assertEqual([app.fresh_ok(k, g, gip, 5, 2) for k in "bcde"], [True, True, True, False])  # a used 2, so the global 5 is reached after three more

    def test_no_global_cap_by_default_only_per_visitor(self):
        self.assertEqual(app.FRESH_MAX, 0)
        self.assertEqual(app.CHART_FRESH_MAX, 0)
        g, gip = app.deque(), app.defaultdict(app.deque)
        self.assertTrue(all(app.fresh_ok("v%d" % i, g, gip, 0, 2) for i in range(500)))  # 500 different visitors, none refused

    def test_opening_the_list_counts_as_a_visit(self):
        import http.client, threading
        app.listing.TOUCHED[0] = 0.0
        srv = app.ThreadingHTTPServer(("127.0.0.1", 0), app.H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1])
        c.request("GET", "/api/list")
        c.getresponse().read()
        srv.shutdown()
        self.assertGreater(app.listing.TOUCHED[0], 0)

    def test_busy_returns_503_not_a_vendor_call(self):
        app.FRESH.clear()
        app._IPFRESH.clear()
        app.FRESH_MAX, app.FRESH_PER_IP = 0, 0
        app._CHECKS.clear()
        app.trust.check = lambda *a: self.fail("vendor was called")
        with self.assertRaises(app.Busy):
            app.check_any("So11111111111111111111111111111111111111112")

    def test_list_refresh_is_not_capped(self):
        app.FRESH_MAX = 0
        app._CHECKS.clear()
        app.trust.check = lambda a, r: {"vendor": {}}
        out = app.check_any("So11111111111111111111111111111111111111112", {"row": 1})
        self.assertIn("verdict", out)


if __name__ == "__main__":
    unittest.main()
