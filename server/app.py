"""TrueChart API and static pages, standard library only.
POST /api/orders {mint, fields} -> order with pay_url | GET /api/orders/<id> -> checks the chain, returns status | GET /api/profile/<mint>
usage: python3 server/app.py [port]   (default 8787, localhost only)"""
import gzip
import ipaddress
import json
import re
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict, deque
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import listing  # noqa: E402
import market  # noqa: E402
import coingecko  # noqa: E402
import flight  # noqa: E402
import near_trust  # noqa: E402
import trust  # noqa: E402
import verdict  # noqa: E402
import orders  # noqa: E402

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web")
HITS = defaultdict(list)  # in memory only, never written to disk
LIMIT, READ_LIMIT, WINDOW, MAX_BODY = 20, 120, 3600, 4096  # orders 20/h, coin checks 120/h per address
CHART_LIMIT = 600  # chart reads are one cheap cached vendor call, so they get their own larger budget
FRESH_MAX = int(os.environ.get("TC_FRESH_PER_MIN", "0"))  # 0 = no limit across all visitors together (owner choice); set a number to cap what a crowd can spend
FRESH = deque()
FRESH_PER_IP = int(os.environ.get("TC_FRESH_PER_IP_MIN", "10"))  # one visitor's share of the global cap, so one visitor cannot use it all
_IPFRESH = defaultdict(deque)
_FLOCK = threading.Lock()
_HLOCK = threading.Lock()
STARTED = time.time()
TRUST_PROXY = os.environ.get("TC_TRUST_PROXY") == "1"  # behind a proxy that appends the real client address to X-Forwarded-For


class Busy(Exception):
    pass


CHART_FRESH_MAX = int(os.environ.get("TC_CHART_FRESH_PER_MIN", "0"))  # 0 = no limit across all visitors; each uncached chart is one paid vendor call
CHART_FRESH_PER_IP = int(os.environ.get("TC_CHART_FRESH_PER_IP_MIN", "20"))
_CFRESH = deque()
_CIPFRESH = defaultdict(deque)


def fresh_ok(ip="-", g=None, gip=None, gmax=None, ipmax=None):
    g, gip = (FRESH, _IPFRESH) if g is None else (g, gip)
    gmax, ipmax = (FRESH_MAX, FRESH_PER_IP) if gmax is None else (gmax, ipmax)
    now = time.time()
    with _FLOCK:
        for q in (g, gip[ip]):
            while q and now - q[0] > 60:
                q.popleft()
        if (gmax and len(g) >= gmax) or len(gip[ip]) >= ipmax:
            return False
        g.append(now)
        gip[ip].append(now)
        if len(gip) > 5000:
            for k in [k for k, q in gip.items() if not q or now - q[-1] > 60]:
                del gip[k]
        return True
CSP = "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors " + ("'self'" if os.environ.get("TC_DEMO") == "1" else "'none'")
COMPRESSIBLE = {"application/json", "text/html", "text/css", "text/javascript", "image/svg+xml"}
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


def check_any(addr, record=None, ip="-"):
    """Verdict for a pasted Solana mint or NEAR account. Cached 60s so a repeated paste costs one vendor call. ValueError on a bad address."""
    chain = verdict.chain_of(addr)
    if not chain:
        raise ValueError("not a Solana mint or NEAR account")
    with flight.lock(("check", addr)):
        return _check_locked(addr, chain, record, ip)


def _check_locked(addr, chain, record, ip):
    hit = _CHECKS.get(addr)
    if hit and time.time() - hit[0] < 60:
        if chain == "solana" and record is None and "second" not in hit[1]:  # cached by the list, which skips the second source
            hit[1]["second"] = coingecko.read(addr)
        return hit[1]
    if record is None and not fresh_ok(ip):  # a pasted coin, not the list refresh
        raise Busy()
    second = None
    if chain == "solana" and record is None:  # a pasted coin: the second source runs while our own reads do
        second = ThreadPoolExecutor(1).submit(coingecko.read, addr)
    t = trust.check(addr, record) if chain == "solana" else near_trust.cached_check(addr)
    word, why = (verdict.solana if chain == "solana" else verdict.near)(t)
    out = {"chain": chain, "address": addr, "verdict": word or "Unread", "why": why, "detail": t}
    if chain == "solana" and record is None:  # a pasted coin, not a list row: a second source costs 2 calls
        out["second"] = second.result()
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


def orders_off():
    """Paid orders are off when asked (TC_ORDERS=off), or on a host with a wiped disk (TC_REQUIRE_DB=1) until a hosted database is set."""
    return os.environ.get("TC_ORDERS") == "off" or (os.environ.get("TC_REQUIRE_DB") == "1" and not os.environ.get("TURSO_URL"))


class H(BaseHTTPRequestHandler):
    timeout = 15  # drop stalled connections
    def _send(self, code, body, ctype="application/json", cache="no-store"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        gz = len(data) > 600 and "gzip" in self.headers.get("Accept-Encoding", "") and ctype.split(";")[0] in COMPRESSIBLE
        if gz:
            data = gzip.compress(data, 6)
        self.send_response(code)
        hdr = [("Content-Type", ctype), ("Content-Length", str(len(data))), ("Content-Security-Policy", CSP),
               ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Cache-Control", cache), ("Vary", "Accept-Encoding")]
        for k, v in hdr + ([("Content-Encoding", "gzip")] if gz else []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _ip(self):
        xf = self.headers.get("X-Forwarded-For", "")
        ip = xf.split(",")[-1].strip()[:45] if TRUST_PROXY and xf else self.client_address[0]
        try:  # normalise first: "2001:db8::1" and "2001:db8:0:0::1" are the same visitor; IPv6 counts by /64, v4-mapped as its IPv4
            a = ipaddress.ip_address(ip.split("%")[0])
            if a.version == 6:
                a = a.ipv4_mapped or ipaddress.ip_network(f"{a}/64", strict=False).network_address
            return str(a)
        except ValueError:
            return self.client_address[0]  # a forwarded value that is not an address must not become its own visitor

    def _limited(self, reads=False, cap=None):
        key, now = (self._ip(), reads), time.time()
        with _HLOCK:
            HITS[key] = [t for t in HITS[key] if now - t < WINDOW]
            HITS[key].append(now)
            if len(HITS) > 20000:  # make room: expired visitors first, then the least recently active ones
                for k in [k for k, v in HITS.items() if not v or now - v[-1] > WINDOW]:
                    del HITS[k]
                if len(HITS) > 20000:
                    for k in sorted(HITS, key=lambda k: HITS[k][-1])[:5000]:
                        if k != key:
                            del HITS[k]
            return len(HITS[key]) > (cap or (READ_LIMIT if reads else LIMIT))

    def do_POST(self):
        if orders_off():  # a host with a disk that is wiped on restart must not take paid orders
            return self._send(404, {"error": "not found"})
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
            if orders_off() and p.startswith(("/api/orders/", "/api/profile/", "/api/price")):
                return self._send(404, {"error": "not found"})
            if p == "/healthz":  # for the host's uptime check: no vendor calls, so it costs nothing
                at = listing.LIST.get("at")
                return self._send(200, {"ok": True, "uptime_s": int(time.time() - STARTED), "list_age_s": int(time.time() - at) if at else None, "fresh_last_min": len(FRESH)})
            if p in ("/api/list", "/api/new"):
                listing.touch()  # someone is looking, so the lists may spend chain reads
            if p == "/api/list":
                return self._send(200, dict(demo_file("list"), at=int(time.time())) if DEMO else listing.LIST)
            if p == "/api/new":
                return self._send(200, dict(demo_file("new"), at=int(time.time())) if DEMO else listing.NEW)
            if p.startswith("/api/chart/"):
                if self._limited("chart", CHART_LIMIT):
                    return self._send(429, {"error": "too many reads from here, try later"})
                mint, tf = p.rsplit("/", 1)[1], (parse_qs(urlparse(self.path).query).get("tf") or ["5m"])[0]
                if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", mint):
                    return self._send(400, {"error": "bad mint"})
                if DEMO:
                    d = demo_file("chart")
                    return self._send(200, {"tf": tf, "candles": d["candles"]})
                if tf in market.SPAN and not market.cached(mint, tf) and not fresh_ok(self._ip(), _CFRESH, _CIPFRESH, CHART_FRESH_MAX, CHART_FRESH_PER_IP):
                    raise Busy()  # an uncached chart is one paid vendor call: capped like uncached checks
                return self._send(200, {"tf": tf, "candles": market.candles(mint, tf)})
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
                return self._send(200, check_any(p.rsplit("/", 1)[1], None, self._ip()))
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
        except Busy:
            return self._send(503, {"error": "busy right now, try again in a minute"})
        except Exception:
            return self._send(502, {"error": "chain read failed, try again"})
        self._static(p)

    def _static(self, p):
        name = {"/": "market.html", "/trending": "market.html", "/new": "market.html", "/pay": "pay.html", "/watch": "watch.html", "/how": "how.html", "/creators": "creators.html"}.get(p.rstrip("/") or "/")
        if name is None:
            name = "check.html" if p.startswith("/coin/") else p.lstrip("/")
        full = os.path.realpath(os.path.join(WEB, name))
        if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
            return self._send(404, b'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Not found</title><link rel="stylesheet" href="/site.css"><header id="hd"><a class="mark" href="/">TrueChart</a></header><div class="page"><h1>Nothing here.</h1><p class="lede">That page does not exist.</p><a class="cta" href="/">Check a coin</a></div><footer id="ft"></footer><script src="/site.js"></script>', "text/html; charset=utf-8")
        self._send(200, open(full, "rb").read(), TYPES.get(os.path.splitext(full)[1], "application/octet-stream"), "public, max-age=300")

    def log_message(self, *a):  # no access log: nothing about visitors is kept
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    if not DEMO:
        listing.start(check_any)
    print(f"http://127.0.0.1:{port}/  price {orders.PRICE_USDC:g} USDC")
    ThreadingHTTPServer((os.environ.get("TC_HOST", "127.0.0.1"), port), H).serve_forever()
