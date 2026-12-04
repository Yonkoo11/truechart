"""CoinGecko holder-history study (2026-12-04). For coins in research/rug.db (t0 reads + later liquidity), fetch CoinGecko's holders_chart and
(1) compare CoinGecko's holder count at our t0 with our own chain count (time-matched agreement);
(2) ask whether a holder-count collapse after t0 goes with a drained pool (liquidity <= 10% of t0). Association only: a collapse after t0 is not a t0 predictor.
usage: python3 scripts/cg_holders_study.py [N=120]   (needs COINGECKO_API_KEY via core/trust._env; writes research/cg_holders.json)"""
import json, os, random, sqlite3, statistics, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "core"))
import trust  # noqa: E402

trust._env()
KEY = os.environ["COINGECKO_API_KEY"]


def chart(mint):
    r = urllib.request.Request(f"https://pro-api.coingecko.com/api/v3/onchain/networks/solana/tokens/{mint}/holders_chart?days=30",
                               headers={"x-cg-pro-api-key": KEY, "accept": "application/json"})
    pts = json.load(urllib.request.urlopen(r, timeout=20))["data"]["attributes"]["token_holders_list"]
    return [(time.mktime(time.strptime(t[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone, n) for t, n in pts if n is not None]


def main(n):
    db = sqlite3.connect(os.path.join(ROOT, "research/rug.db"))
    rows = db.execute("select t.id,t.at,t.liq,o.liq,t.chk from t0 t join out o on o.id=t.id where o.err is null and t.liq>1000").fetchall()
    random.seed(7)
    random.shuffle(rows)
    out = []
    for mint, at, liq0, liq1, chk in rows:
        if len(out) >= n:
            break
        h = json.loads(chk).get("holders") or {}
        if h.get("truncated") or not h.get("holders_on_chain"):
            continue
        try:
            pts = chart(mint)
        except Exception as e:
            out.append({"mint": mint, "err": str(e)[:60]})
            continue
        time.sleep(0.25)
        if not pts:
            out.append({"mint": mint, "err": "no points"})
            continue
        near = min(pts, key=lambda p: abs(p[0] - at))
        after = [p[1] for p in pts if p[0] >= at]
        out.append({"mint": mint, "ours": h["holders_on_chain"], "cg_t0": near[1], "gap_min": round(abs(near[0] - at) / 60), "cg_after_min": min(after) if after else None,
                    "cg_after_last": after[-1] if after else None, "drained": liq1 <= 0.1 * liq0})
    json.dump(out, open(os.path.join(ROOT, "research/cg_holders.json"), "w"))
    ok = [o for o in out if "ours" in o and o["gap_min"] <= 60]
    print("coins asked", len(out), "with a time-matched point (<=60 min)", len(ok), "errors", sum(1 for o in out if "err" in o))
    ratio = [o["cg_t0"] / o["ours"] for o in ok if o["ours"]]
    print("CG/ours holder ratio at t0: median %.2f, within 2x: %d of %d" % (statistics.median(ratio), sum(1 / 2 <= r <= 2 for r in ratio), len(ratio)))
    col = [o for o in ok if o["cg_after_min"] is not None and o["cg_t0"] >= 50]
    for name, f in (("halved after t0", lambda o: o["cg_after_min"] <= 0.5 * o["cg_t0"]), ("not halved", lambda o: o["cg_after_min"] > 0.5 * o["cg_t0"])):
        g = [o for o in col if f(o)]
        print("%-16s n=%3d  pool drained >=90%%: %d (%.0f%%)" % (name, len(g), sum(o["drained"] for o in g), 100 * sum(o["drained"] for o in g) / max(1, len(g))))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 120)
