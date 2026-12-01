"""TrueChart API and static pages, standard library only.
POST /api/orders {mint, fields} -> order with pay_url | GET /api/orders/<id> -> checks the chain, returns status | GET /api/profile/<mint>
usage: python3 server/app.py [port]   (default 8787, localhost only)"""
import json
import re
import os
import sys
import time
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import listing  # noqa: E402
import near_trust  # noqa: E402
import trust  # noqa: E402
import verdict  # noqa: E402
import orders  # noqa: E402

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web")
HITS = defaultdict(list)  # in memory only, never written to disk
LIMIT, READ_LIMIT, WINDOW, MAX_BODY = 20, 60, 3600, 4096  # orders 20/h, chain reads 60/h per address
CSP = "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}


DEMO = os.environ.get("TC_DEMO") == "1"  # serve saved sample data from server/demo, no API keys needed (for design work)
DEMO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo")


def demo_file(name):
    """Saved sample JSON by exact mint or alias (thin, unverified); None if there is no such sample."""
    if not re.fullmatch(r"[A-Za-z0-9]{1,64}", name):
        return None
    f = os.path.join(DEMO_DIR, name + ".json")
    return json.load(open(f)) if os.path.isfile(f) else None


_CHECKS = {}
_SEEN = {}  # mint -> (time, liquidity_usd) of the last fresh read, memory only


def check_any(addr, record=None):
    """Verdict for a pasted Solana mint or NEAR account. Cached 60s so a repeated paste costs one vendor call. ValueError on a bad address."""
    chain = verdict.chain_of(addr)
    if not chain:
        raise ValueError("not a Solana mint or NEAR account")
    hit = _CHECKS.get(addr)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    t = trust.check(addr, record) if chain == "solana" else near_trust.cached_check(addr)
    word, why = (verdict.solana if chain == "solana" else verdict.near)(t)
    out = {"chain": chain, "address": addr, "verdict": word or "Unread", "why": why, "detail": t}
    liq = (t.get("vendor") or {}).get("liquidity_usd")
    prev = _SEEN.get(addr)  # baseline: the highest liquidity seen in the last 3 hours
    if liq is not None and liq > 0:
        if prev and time.time() - prev[0] < 10800 and liq < 0.6 * prev[1]:
            out["liq_prev"] = {"usd": prev[1], "age_s": int(time.time() - prev[0])}
        elif not prev or time.time() - prev[0] >= 10800 or liq >= prev[1]:
            _SEEN[addr] = (time.time(), liq)
    if len(_SEEN) > 2000:
        _SEEN.clear()
    if len(_CHECKS) > 300:
        _CHECKS.clear()
    _CHECKS[addr] = (time.time(), out)
    return out


class H(BaseHTTPRequestHandler):
    timeout = 15  # drop stalled connections
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(data))), ("Content-Security-Policy", CSP),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _limited(self, reads=False):
        key, now = (self.client_address[0], reads), time.time()
        HITS[key] = [t for t in HITS[key] if now - t < WINDOW]
        HITS[key].append(now)
        return len(HITS[key]) > (READ_LIMIT if reads else LIMIT)

    def do_POST(self):
        m = re.fullmatch(r"/api/orders/([0-9a-f]{16})/zec", self.path)
        if self.path != "/api/orders" and not m:
            return self._send(404, {"error": "not found"})
        if self._limited():
            return self._send(429, {"error": "too many orders from here, try later"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n < 0 or n > MAX_BODY:
                return self._send(413, {"error": "request too large or invalid"})
            b = json.loads(self.rfile.read(n) or b"{}")
            if m:
                return self._send(200, orders.start_zec(m.group(1), str(b.get("refund_to", ""))))
            self._send(201, orders.create_order(b.get("mint", ""), b.get("fields")))
        except (orders.Bad, ValueError) as e:
            self._send(400, {"error": str(e) if isinstance(e, orders.Bad) else "bad request"})
        except Exception:
            self._send(502, {"error": "chain read failed, try again"})

    def do_GET(self):
        p = self.path.split("?")[0]
        try:
            if p == "/api/list":
                return self._send(200, dict(demo_file("list"), at=int(time.time())) if DEMO else listing.LIST)
            if p == "/api/price":
                return self._send(200, {"usdc": orders.PRICE_USDC})
            if p.startswith("/api/orders/"):
                return self._send(200, orders.check_order(p.rsplit("/", 1)[1]))
            if p.startswith("/api/check/"):
                if self._limited(True):
                    return self._send(429, {"error": "too many reads from here, try later"})
                if DEMO:
                    d = demo_file(p.rsplit("/", 1)[1])
                    return self._send(200 if d else 404, d or {"error": "demo mode: try one of the sample coins on the home page, or /coin/thin, /coin/unverified"})
                return self._send(200, check_any(p.rsplit("/", 1)[1]))
            if p.startswith("/api/near/"):
                if self._limited(True):
                    return self._send(429, {"error": "too many reads from here, try later"})
                return self._send(200, near_trust.cached_check(p.rsplit("/", 1)[1]))
            if p.startswith("/api/profile/"):
                prof = orders.get_profile(p.rsplit("/", 1)[1])
                return self._send(200 if prof else 404, prof or {"error": "no paid update"})
        except ValueError:
            return self._send(400, {"error": "bad account id"})
        except orders.Bad as e:
            return self._send(404, {"error": str(e)})
        except Exception:
            return self._send(502, {"error": "chain read failed, try again"})
        self._static(p)

    def _static(self, p):
        name = {"/": "check.html", "/pay": "pay.html", "/trending": "trending.html", "/how": "how.html", "/creators": "creators.html"}.get(p.rstrip("/") or "/")
        if name is None:
            name = "check.html" if p.startswith("/coin/") else p.lstrip("/")
        full = os.path.realpath(os.path.join(WEB, name))
        if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
            return self._send(404, b'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Not found</title><link rel="stylesheet" href="/site.css"><header id="hd"><a class="mark" href="/">TrueChart</a></header><div class="page"><h1>Nothing here.</h1><p class="lede">That page does not exist.</p><a class="cta" href="/">Check a coin</a></div><footer id="ft"></footer><script src="/site.js"></script>', "text/html; charset=utf-8")
        self._send(200, open(full, "rb").read(), TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))

    def log_message(self, *a):  # no access log: nothing about visitors is kept
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    if not DEMO:
        listing.start(check_any)
    print(f"http://127.0.0.1:{port}/  price {orders.PRICE_USDC:g} USDC")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
