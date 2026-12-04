import gzip, http.client, json, os, sys, threading, unittest
from http.server import ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import listing  # noqa: E402
import app  # noqa: E402


class T(unittest.TestCase):
    def test_list_row_drops_embedded_images(self):
        r = {"token": {"mint": "M" * 40, "symbol": "X", "name": "x", "image": "data:image/png;base64," + "A" * 50000},
             "pools": [{"liquidity": {"usd": 5}, "price": {"usd": 1}}]}
        row = listing._row(r, lambda m, rec: {"verdict": "Clear", "why": ""})
        self.assertEqual(row["image"], "")
        self.assertLess(len(json.dumps(row)), 1000)

    def test_gzip_and_cache_headers(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), app.H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def get(p, enc=True):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)  # not urllib: other tests replace its urlopen
                c.request("GET", p, headers={"Accept-Encoding": "gzip"} if enc else {})
                return c.getresponse()
            r = get("/site.css")
            self.assertEqual(r.headers["Content-Encoding"], "gzip")
            self.assertEqual(gzip.decompress(r.read()), open(os.path.join(app.WEB, "site.css"), "rb").read())
            self.assertIn("max-age", r.headers["Cache-Control"])
            r = get("/site.css", enc=False)
            self.assertIsNone(r.headers["Content-Encoding"])
            self.assertEqual(get("/healthz").headers["Cache-Control"], "no-store")
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
