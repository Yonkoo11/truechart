"""Trending Solana coins with our verdict per row, rebuilt in the background every 10 minutes and kept in memory only.
Rows come from Solana Tracker trending (price, liquidity, change); the verdict is ours, from the same check as the paste box."""
import json
import os
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import trust

LIST = {"rows": [], "at": None}
NEW = {"rows": [], "at": None}  # newest pools with real liquidity, same row shape
EVERY, SIZE = 600, 20
NEW_MIN_LIQ, NEW_SIZE = 3000, 15
IDLE_S = 1800  # nobody has opened a list for this long: stop spending chain reads on it
TOUCHED = [0.0]


def touch():
    TOUCHED[0] = time.time()  # a verdict costs chain reads, so only pools worth checking get one
SAVED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "list.json")  # public market rows only, so a restart shows the last list while the new one builds


def _load():
    for store, f in ((LIST, SAVED), (NEW, SAVED.replace("list.json", "new.json"))):
        try:
            d = json.load(open(f))
            if d.get("rows") and d.get("at") and time.time() - d["at"] < 6 * 3600:
                store.update(rows=d["rows"], at=d["at"])
        except (OSError, ValueError):
            pass


def _trending():
    h = {"x-api-key": os.environ["SOLANATRACKER_API_KEY"], "User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request("https://data.solanatracker.io/tokens/trending?timeframe=1h", headers=h)
    return json.load(urllib.request.urlopen(req, timeout=30))[:SIZE]


def _newest():
    h = {"x-api-key": os.environ["SOLANATRACKER_API_KEY"], "User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request("https://data.solanatracker.io/tokens/latest", headers=h)
    rows = [r for r in json.load(urllib.request.urlopen(req, timeout=30)) if r.get("pools") and max(p["liquidity"]["usd"] for p in r["pools"]) >= NEW_MIN_LIQ]
    return rows[:NEW_SIZE]


def _row(r, check):  # check(mint, record) reuses this row so the list costs one vendor call, not 21
    tk = r["token"]
    pool = max(r["pools"], key=lambda p: p["liquidity"]["usd"])
    ev = r.get("events", {})
    try:
        v = check(tk["mint"], r)
        word, why = v["verdict"], v["why"]
    except Exception:
        word, why = "Unread", ""
    return {"mint": tk["mint"], "symbol": tk["symbol"][:12], "name": tk["name"][:22], "image": tk.get("image") or "",
            "verdict": word, "why": why, "price": pool["price"]["usd"], "liquidity": pool["liquidity"]["usd"],
            "h1": ev.get("1h", {}).get("priceChangePercentage"), "h24": ev.get("24h", {}).get("priceChangePercentage"),
            "age_s": max(0, int(time.time()) - int(pool["createdAt"] / 1000)) if pool.get("createdAt") else None}


def refresh(check, src=_trending, store=LIST, saved=SAVED):
    rows = src()
    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(lambda r: _row(r, check), rows))
    store["rows"], store["at"] = out, int(time.time())
    try:
        os.makedirs(os.path.dirname(saved), exist_ok=True)
        json.dump(store, open(saved, "w"))
    except OSError:
        pass


def start(check):
    _load()
    if not os.environ.get("TC_LAZY"):
        touch()  # the first run after a start counts as a visit; a host that sleeps and wakes sets TC_LAZY so a wake-up with nobody there spends nothing

    def loop():
        trust._env()
        last = {}
        while True:
            if time.time() - TOUCHED[0] < IDLE_S:
                for src, store, saved in ((_trending, LIST, SAVED), (_newest, NEW, SAVED.replace("list.json", "new.json"))):
                    if time.time() - last.get(saved, 0) >= EVERY:
                        last[saved] = time.time()
                        try:
                            refresh(check, src, store, saved)
                        except Exception:
                            pass  # keep the old list; the page shows its age
            time.sleep(5 if os.environ.get("TC_LAZY") else 30)
    threading.Thread(target=loop, daemon=True).start()
