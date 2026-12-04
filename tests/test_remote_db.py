"""Runs the whole order suite through the hosted-database adapter, against a local stand-in that speaks the Turso HTTP pipeline format
(backed by SQLite). Proves the adapter and orders.py agree; it does not prove Turso's real server behaves the same."""
import json
import os
import sqlite3
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_orders  # noqa: E402

DB = sqlite3.connect(":memory:", check_same_thread=False)
LOCK = threading.Lock()


def run(stmt):
    args = [None if a["type"] == "null" else (int(a["value"]) if a["type"] == "integer" else a["value"]) for a in stmt.get("args", [])]
    try:
        with LOCK:
            cur = DB.execute(stmt["sql"], args)
            rows = cur.fetchall()
            DB.commit()
            names = [d[0] for d in cur.description or []]
            enc = lambda v: {"type": "null"} if v is None else ({"type": "integer", "value": str(v)} if isinstance(v, int) else {"type": "text", "value": v})
            return {"type": "ok", "response": {"type": "execute", "result": {"cols": [{"name": n} for n in names],
                    "rows": [[enc(v) for v in r] for r in rows], "affected_row_count": max(cur.rowcount, 0)}}}
    except sqlite3.Error as e:
        return {"type": "error", "error": {"message": str(e)}}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        assert self.headers["Authorization"] == "Bearer tok"
        reqs = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["requests"]
        out = [run(r["stmt"]) if r["type"] == "execute" else {"type": "ok", "response": {"type": "close"}} for r in reqs]
        b = json.dumps({"results": out}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


class RemoteOrders(test_orders.Orders):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        os.environ["TURSO_URL"] = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        os.environ["TURSO_TOKEN"] = "tok"

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("TURSO_URL"); os.environ.pop("TURSO_TOKEN")
        cls.srv.shutdown()

    def test_zz_orders_really_live_in_the_hosted_db(self):
        self.order()
        self.assertGreater(DB.execute("SELECT count(*) FROM orders").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
