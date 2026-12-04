"""Head-to-head on the same Solana coins: our vendor, CoinGecko on-chain, DexScreener public API. Field by field, no scoring by feel.
usage: python3 scripts/matrix.py   -> research/matrix.json and a printed summary. Truth is not invented: price has no ground truth here, so sources are compared with each other."""
import json, os, sqlite3, statistics as st, sys, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import trust  # noqa: E402
import coingecko  # noqa: E402

trust._env()
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def ds(mint):
    t = time.time()
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request("https://api.dexscreener.com/latest/dex/tokens/" + mint, headers={"User-Agent": "Mozilla/5.0"}), timeout=15))
    except Exception:
        return None, time.time() - t
    ps = [p for p in (d.get("pairs") or []) if p.get("chainId") == "solana" and p["baseToken"]["address"] == mint]
    return (max(ps, key=lambda p: (p.get("liquidity") or {}).get("usd") or 0) if ps else None), time.time() - t


def vendor(mint):
    t = time.time()
    try:
        r = json.load(urllib.request.urlopen(urllib.request.Request("https://data.solanatracker.io/tokens/" + mint, headers={"x-api-key": os.environ["SOLANATRACKER_API_KEY"], "User-Agent": "Mozilla/5.0"}), timeout=20))
        p = max(r["pools"], key=lambda p: p["liquidity"]["usd"])
        return {"price": p["price"]["usd"], "liq": p["liquidity"]["usd"], "vol": (p.get("txns") or {}).get("volume24h")}, time.time() - t
    except Exception:
        return None, time.time() - t


def cg(mint):
    t = time.time()
    try:
        a = coingecko._get(mint)
        return {"price": coingecko._num(a.get("price_usd")), "liq": coingecko._num(a.get("total_reserve_in_usd")), "vol": coingecko._num((a.get("volume_usd") or {}).get("h24")), "attrs": a}, time.time() - t
    except Exception:
        return None, time.time() - t


def main():
    mints = [r["mint"] for r in json.load(open(os.path.join(R, "data", "list.json")))["rows"]]
    db = sqlite3.connect(os.path.join(R, "research", "rug.db"))
    for (i,) in db.execute("select id from t0 order by at desc limit 400"):
        if len(mints) >= 50:
            break
        if i not in mints and ds(i)[0] and (ds(i)[0].get("liquidity") or {}).get("usd", 0) > 1000:
            mints.append(i)
        time.sleep(0.2)
    rows, lat = [], {"ds": [], "vendor": [], "cg": []}
    for m in mints:
        d, a = ds(m)
        v, b = vendor(m)
        c, e = cg(m)
        lat["ds"].append(a); lat["vendor"].append(b); lat["cg"].append(e)
        rows.append({"mint": m, "ds": d and {"price": float(d["priceUsd"]), "liq": (d.get("liquidity") or {}).get("usd"), "vol": (d.get("volume") or {}).get("h24"), "labels": d.get("labels"), "has_info": bool(d.get("info")), "created": d.get("pairCreatedAt"), "dex": d.get("dexId")},
                     "vendor": v, "cg": c and {k: c[k] for k in ("price", "liq", "vol")}, "cg_gt": c and c["attrs"].get("gt_score"), "cg_honeypot": c and c["attrs"].get("is_honeypot")})
        time.sleep(0.3)
    json.dump({"at": int(time.time()), "rows": rows, "latency_s": {k: round(st.median(v), 2) for k, v in lat.items()}}, open(os.path.join(R, "research", "matrix.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
