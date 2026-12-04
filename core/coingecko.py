"""Second opinion from CoinGecko on-chain data (Analyst key, pro-api root). Never part of the verdict: shown beside our own reads.
Fields are CoinGecko's: pool reserve and 24h volume from the token endpoint; holder count, authorities and honeypot flag from /info.
Measured 2026-12-01 on 20 trending coins: volume within 2x on 19, holders within 2x on 10 of 10, authorities agree on 14 of 14,
the token endpoint's pool total read about half the real pool (the 2026-12-01 guess that it tracks one side of the pool was wrong in cause: the /pools figure
matches DexScreener, 13 coins, 2026-12-04), so the pool size now comes from /pools."""
import json
import os
import time
import urllib.request

BASE = "https://pro-api.coingecko.com/api/v3/onchain/networks/solana/tokens/"
_C = {}  # mint -> (time, result); 5 minutes, memory only


def _get(path):
    req = urllib.request.Request(BASE + path, headers={"x-cg-pro-api-key": os.environ["COINGECKO_API_KEY"], "accept": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=8))["data"]["attributes"]


def top_pool_usd(pools):
    """Largest single pool's reserve in USD from CoinGecko's /pools list. The token endpoint's total_reserve_in_usd reads about half of this:
    measured 2026-12-04 on 13 coins, token total / DexScreener top pool median 0.51, per-pool figure within a few percent of DexScreener."""
    v = [_num((p.get("attributes") or {}).get("reserve_in_usd")) for p in pools or []]
    v = [x for x in v if x is not None]
    return max(v) if v else None


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def holders_trend(pts):
    """Holder count over the last 24h from CoinGecko snapshots: {now, peak, drop_pct}. Shown as a fact, never part of the verdict
    (measured 2026-12-04, scripts/cg_holders_study.py: a later halving goes with a drained pool, but that is after the fact, not a t0 predictor)."""
    pts = [p for p in pts if len(p) > 1 and p[1] is not None and p[0]]
    if not pts:
        return None
    last = time.mktime(time.strptime(pts[-1][0][:19], "%Y-%m-%dT%H:%M:%S"))
    n = [p[1] for p in pts if last - time.mktime(time.strptime(p[0][:19], "%Y-%m-%dT%H:%M:%S")) <= 86400]
    if len(n) < 3:
        return None
    peak, now = max(n), n[-1]
    return {"now": now, "peak": peak, "drop_pct": round(100 * (peak - now) / peak) if peak else 0}


def read(mint):
    """{pool_usd, volume24h, holders, mint_authority_none, freeze_authority_none, honeypot} or None when the key is missing or CoinGecko has no answer."""
    if not os.environ.get("COINGECKO_API_KEY"):
        return None
    hit = _C.get(mint)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    try:
        t, i = _get(mint), _get(mint + "/info")
    except Exception:
        return None
    try:
        r = urllib.request.Request(BASE + mint + "/pools?page=1", headers={"x-cg-pro-api-key": os.environ["COINGECKO_API_KEY"], "accept": "application/json"})
        pool = top_pool_usd(json.load(urllib.request.urlopen(r, timeout=8)).get("data"))
    except Exception:
        pool = None
    try:
        trend = holders_trend(_get(mint + "/holders_chart?days=7").get("token_holders_list") or [])
    except Exception:
        trend = None  # the trend is extra; the rest still shows
    none = lambda v: None if v is None else v in ("no", "", None)  # noqa: E731
    out = {"pool_usd": pool if pool is not None else _num(t.get("total_reserve_in_usd")), "pool_source": "pools" if pool is not None else "token total", "volume24h": _num((t.get("volume_usd") or {}).get("h24")),
           "holders": (i.get("holders") or {}).get("count"), "mint_authority_none": none(i.get("mint_authority")),
           "freeze_authority_none": none(i.get("freeze_authority")), "honeypot": i.get("is_honeypot"), "holders_trend": trend}
    if len(_C) > 500:
        _C.clear()
    _C[mint] = (time.time(), out)
    return out
