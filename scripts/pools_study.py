"""All-pools depth study (2026-12-04): does one pool understate a coin's depth, and do two independent sources agree on the total?
For the 50 coins in research/matrix.json: CoinGecko /pools (sum of reserve_in_usd) vs DexScreener /tokens (sum of liquidity.usd over solana pairs),
read within seconds of each other. usage: python3 scripts/pools_study.py  -> research/pools.json"""
import json, os, statistics as st, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "core"))
import trust  # noqa: E402

trust._env()
KEY = os.environ["COINGECKO_API_KEY"]


def get(url, hdr=None):
    for wait in (0, 4, 10):
        time.sleep(wait)
        try:
            return _get(url, hdr)
        except Exception as e:
            err = e
    raise err


def _get(url, hdr=None):
    h = dict(hdr or {"accept": "application/json"})
    h["User-Agent"] = "truechart-research/1.0"
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=20))


out = []
for r in json.load(open(os.path.join(ROOT, "research/matrix.json")))["rows"]:
    m = r["mint"]
    try:
        cg = get(f"https://pro-api.coingecko.com/api/v3/onchain/networks/solana/tokens/{m}/pools?page=1", {"x-cg-pro-api-key": KEY, "accept": "application/json"})["data"]
        ds = [p for p in (get(f"https://api.dexscreener.com/latest/dex/tokens/{m}").get("pairs") or []) if p.get("chainId") == "solana"]
    except Exception as e:
        out.append({"mint": m, "err": str(e)[:50]}); continue
    c = sorted((float(p["attributes"].get("reserve_in_usd") or 0) for p in cg), reverse=True)
    d = sorted((float((p.get("liquidity") or {}).get("usd") or 0) for p in ds), reverse=True)
    out.append({"mint": m, "cg_n": len(c), "cg_top": c[0] if c else 0, "cg_sum": sum(c), "ds_n": len(d), "ds_top": d[0] if d else 0, "ds_sum": sum(d)})
    time.sleep(1.2)
json.dump(out, open(os.path.join(ROOT, "research/pools.json"), "w"))
ok = [o for o in out if "cg_n" in o and o["ds_sum"] > 0 and o["cg_sum"] > 0]
if not [o for o in out if 'cg_n' in o]:
    sys.exit('no usable coins: ' + str(out[:2]))
print("coins", len(out), "usable", len(ok), "errors", len(out) - len(ok))
print("coins with >1 pool: CG %d, DS %d" % (sum(o["cg_n"] > 1 for o in ok), sum(o["ds_n"] > 1 for o in ok)))
print("DS sum/top: median %.2f, >=1.5x on %d, >=3x on %d" % (st.median(o["ds_sum"] / o["ds_top"] for o in ok), sum(o["ds_sum"] >= 1.5 * o["ds_top"] for o in ok), sum(o["ds_sum"] >= 3 * o["ds_top"] for o in ok)))
rt = [o["cg_sum"] / o["ds_sum"] for o in ok]
print("CG sum / DS sum: median %.2f, within 2x on %d of %d" % (st.median(rt), sum(.5 <= x <= 2 for x in rt), len(rt)))
rt = [o["cg_top"] / o["ds_top"] for o in ok if o["ds_top"]]
print("CG top / DS top: median %.2f, within 2x on %d of %d" % (st.median(rt), sum(.5 <= x <= 2 for x in rt), len(rt)))
