"""Rug back-test collector (docs/rug-study-prereg.md). Idempotent; stores in research/rug.db.
usage: python3 scripts/rug_collect.py t0 [N]   record N (default 40) new tokens: full check + top-10 holder wallets
       python3 scripts/rug_collect.py out      re-read tokens recorded >= 24h ago: top-10 wallet balances and pool liquidity
       python3 scripts/rug_collect.py loop     t0 then out every 20 minutes, forever"""
import json, os, sqlite3, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "core"))
import trust  # noqa: E402
import verdict  # noqa: E402

trust._env()
db = sqlite3.connect(os.path.join(ROOT, "research/rug.db"), timeout=30, check_same_thread=False)
db.execute("create table if not exists t0(id text primary key, at real, liq real, truncated int, verdict text, chk text, top text)")
db.execute("create table if not exists out(id text primary key, at real, liq real, top_now text, err text)")


def st_liq(mint):
    h = {"x-api-key": os.environ["SOLANATRACKER_API_KEY"], "User-Agent": "Mozilla/5.0"}
    d = json.load(urllib.request.urlopen(urllib.request.Request("https://data.solanatracker.io/tokens/" + mint, headers=h), timeout=30))
    return max((p["liquidity"]["usd"] for p in d.get("pools") or []), default=0)


def creator(deployer):
    """Earlier-coins count for the pool deployer from the vendor: {total, graduated}; None if unreadable (added 2026-12-01, see docs/rug-study-prereg.md)."""
    if not deployer:
        return None
    try:
        h = {"x-api-key": os.environ["SOLANATRACKER_API_KEY"], "User-Agent": "Mozilla/5.0"}
        r = json.load(urllib.request.urlopen(urllib.request.Request("https://data.solanatracker.io/deployer/" + deployer, headers=h), timeout=30))
        return {"total": r.get("total"), "graduated": (r.get("graduated") or {}).get("total")}
    except Exception:
        return None


def one_t0(mint):
    try:
        chk = trust.check(mint)
        if chk.get("status"):
            return
        d, _ = trust.vendor_token(mint)
        pool = max(d["pools"], key=lambda p: p["liquidity"]["usd"])
        exclude = {pool["poolId"], pool.get("curve")} - {None}
        owners, trunc = trust.chain_holders(mint, exclude)
        exclude |= {o for o, a in owners.items() if a > 0 and o in trust.KNOWN_VAULT_AUTHORITIES}
        top = sorted(((o, a) for o, a in owners.items() if a > 0 and o not in exclude), key=lambda x: -x[1])[:10]
        word, _ = verdict.solana(chk)
        chk["creator"] = creator(pool.get("deployer"))
        db.execute("insert or ignore into t0 values(?,?,?,?,?,?,?)", (mint, time.time(), pool["liquidity"]["usd"], int(trunc), word or "Unread", json.dumps(chk), json.dumps(top)))
        db.commit()
    except Exception as e:
        print("t0 skip", mint[:8], str(e)[:60])


def trending():
    h = {"x-api-key": os.environ["SOLANATRACKER_API_KEY"], "User-Agent": "Mozilla/5.0"}
    seen = {}
    for tf in ("1h", "6h", "24h"):
        try:
            for r in json.load(urllib.request.urlopen(urllib.request.Request("https://data.solanatracker.io/tokens/trending?timeframe=" + tf, headers=h), timeout=30)):
                pool = max(r["pools"], key=lambda p: p["liquidity"]["usd"])
                if pool["liquidity"]["usd"] >= 1000 and (r.get("holders") or 0) >= 30:
                    seen[r["token"]["mint"]] = 1
        except Exception as e:
            print("trending skip", tf, str(e)[:60])
        time.sleep(1.1)
    return list(seen)


def do_t0(n=40):
    have = {r[0] for r in db.execute("select id from t0")}
    cand = [m for m in trending() if m not in have][:n]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one_t0, cand))
    print(time.strftime("%F %T"), "t0 attempted", len(cand), "total", db.execute("select count(*) from t0").fetchone()[0])


def balance(owner, mint):
    r = trust.rpc("getTokenAccountsByOwner", [owner, {"mint": mint}, {"encoding": "jsonParsed"}])["value"]
    return sum(int(a["account"]["data"]["parsed"]["info"]["tokenAmount"]["amount"]) for a in r)


def one_out(row):
    mint, top = row[0], json.loads(row[1])
    try:
        now = [(o, balance(o, mint)) for o, _ in top]
        db.execute("insert or ignore into out values(?,?,?,?,?)", (mint, time.time(), st_liq(mint), json.dumps(now), None))
        db.commit()
    except Exception as e:
        print("out skip", mint[:8], str(e)[:60])


def do_out():
    rows = db.execute("select id, top from t0 where at <= ? and id not in (select id from out)", (time.time() - 86400,)).fetchall()
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one_out, rows))
    print(time.strftime("%F %T"), "out attempted", len(rows), "total", db.execute("select count(*) from out").fetchone()[0])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "t0"
    if cmd == "t0":
        do_t0(int(sys.argv[2]) if len(sys.argv) > 2 else 40)
    elif cmd == "out":
        do_out()
    else:
        while True:
            do_t0(); do_out(); time.sleep(1200)
