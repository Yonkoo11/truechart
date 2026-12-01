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
EVERY, SIZE = 600, 20
SAVED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "list.json")  # public market rows only, so a restart shows the last list while the new one builds


def _load():
    try:
        d = json.load(open(SAVED))
        if d.get("rows") and d.get("at") and time.time() - d["at"] < 6 * 3600:
            LIST.update(rows=d["rows"], at=d["at"])
    except (OSError, ValueError):
        pass


def _trending():
    h = {"x-api-key": os.environ["SOLANATRACKER_API_KEY"], "User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request("https://data.solanatracker.io/tokens/trending?timeframe=1h", headers=h)
    return json.load(urllib.request.urlopen(req, timeout=30))[:SIZE]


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
            "h1": ev.get("1h", {}).get("priceChangePercentage"), "h24": ev.get("24h", {}).get("priceChangePercentage")}


def refresh(check):
    rows = _trending()
    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(lambda r: _row(r, check), rows))
    LIST["rows"], LIST["at"] = out, int(time.time())
    try:
        os.makedirs(os.path.dirname(SAVED), exist_ok=True)
        json.dump(LIST, open(SAVED, "w"))
    except OSError:
        pass


def start(check):
    _load()

    def loop():
        trust._env()
        while True:
            try:
                refresh(check)
            except Exception:
                pass  # keep the old list; the page shows its age
            time.sleep(EVERY)
    threading.Thread(target=loop, daemon=True).start()
