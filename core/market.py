"""Price candles for one Solana coin from the market-data vendor (Solana Tracker /chart). Cached 30s, memory only."""
import json
import os
import time
import urllib.request

import flight

SPAN = {"1m": 3 * 3600, "5m": 12 * 3600, "15m": 2 * 86400, "1h": 7 * 86400, "4h": 30 * 86400}  # candle size -> window shown
_C = {}


def cached(mint, tf):
    hit = _C.get((mint, tf))
    return bool(hit and time.time() - hit[0] < 30)


def candles(mint, tf="5m"):
    """[[time, open, high, low, close, volume]] oldest first; ValueError on an unknown size. A gap means no trades in that candle."""
    if tf not in SPAN:
        raise ValueError("bad size")
    with flight.lock(("candles", mint, tf)):
        hit = _C.get((mint, tf))
        if hit and time.time() - hit[0] < 30:
            return hit[1]
        now = int(time.time())
        req = urllib.request.Request(f"https://data.solanatracker.io/chart/{mint}?type={tf}&time_from={now - SPAN[tf]}&time_to={now}",
                                     headers={"x-api-key": os.environ["SOLANATRACKER_API_KEY"], "User-Agent": "Mozilla/5.0"})
        rows = json.load(urllib.request.urlopen(req, timeout=20)).get("oclhv") or []
        out = [[c["time"], c["open"], c["high"], c["low"], c["close"], c["volume"]] for c in rows]
        if len(_C) > 300:
            _C.clear()
        _C[(mint, tf)] = (time.time(), out)
        return out
