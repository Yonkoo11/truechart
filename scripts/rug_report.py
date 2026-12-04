"""Report for docs/rug-study-prereg.md from research/rug.db. No network. usage: python3 scripts/rug_report.py"""
import json, math, os, sqlite3, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "core"))
import trust

DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "research/rug.db")


def wilson(k, n, z=1.96):
    if not n:
        return (0.0, 0.0)
    p, d = k / n, 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def main():
    db = sqlite3.connect(DB)
    ev, dropped = [], 0
    for liq0, trunc, word, chk, top, liq1, now in db.execute("select t.liq, t.truncated, t.verdict, t.chk, t.top, o.liq, o.top_now from t0 t join out o on o.id=t.id"):
        top, now = json.loads(top), json.loads(now)
        if any(w in trust.KNOWN_VAULT_AUTHORITIES for w, _ in top):
            dropped += 1  # recorded before the pool-authority exclusion: its top 10 and flags include a vault (see the amendments in docs/rug-study-prereg.md)
            continue
        s0 = sum(a for _, a in top)
        r1 = None if trunc or not s0 else sum(a for _, a in now) <= 0.5 * s0
        r2 = liq1 <= 0.1 * liq0
        ev.append({"flags": {f["code"] for f in json.loads(chk).get("flags", [])}, "word": word, "r1": r1, "r2": r2, "rug": bool(r1) or r2})
    n = len(ev)
    if not n:
        print("no outcomes yet"); return
    nb = sum(e["rug"] for e in ev)
    lo, hi = wilson(nb, n)
    print(f"dropped (pre-fix, vault in top 10): {dropped}")
    print(f"n={n} rug={nb} base {nb / n:.1%} (95% {lo:.1%}-{hi:.1%}); R1 {sum(1 for e in ev if e['r1'])}, R2 {sum(e['r2'] for e in ev)}")
    codes = sorted({c for e in ev for c in e["flags"]})
    groups = {c: (lambda e, c=c: c in e["flags"]) for c in codes}
    groups.update({f"verdict {w}": (lambda e, w=w: e["word"] == w) for w in ("Risky", "Thin", "Clear")})
    print(f"{'predictor':20}{'flagged':>8}{'rug rate':>10}{'95% interval':>16}{'recall':>8}")
    for g, f in groups.items():
        fl = [e["rug"] for e in ev if f(e)]
        k = sum(fl)
        lo, hi = wilson(k, len(fl))
        print(f"{g:20}{len(fl):>8}{(k / len(fl) if fl else 0):>10.1%}{f'{lo:.1%}-{hi:.1%}':>16}{(k / nb if nb else 0):>8.1%}")


main()
