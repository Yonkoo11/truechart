"""Load test against a running server: python3 scripts/loadtest.py http://127.0.0.1:8801 [requests] [concurrency]
Prints per path: requests, status counts, p50/p95/max ms. Static and cached paths only; never sends unique mints."""
import json, sys, time, urllib.request, urllib.error
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

base = sys.argv[1].rstrip("/")
N = int(sys.argv[2]) if len(sys.argv) > 2 else 500
C = int(sys.argv[3]) if len(sys.argv) > 3 else 50
for _ in range(30):  # a host that sleeps returns an empty list until its first refresh finishes
    rows = json.load(urllib.request.urlopen(base + "/api/list", timeout=60))["rows"]
    if len(rows) > 1:
        break
    time.sleep(8)
mint = rows[1]["mint"]


def hit(path):
    t = time.time()
    try:
        code = urllib.request.urlopen(base + path, timeout=30).status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:
        code = type(e).__name__
    return code, (time.time() - t) * 1000


for path in ["/", "/trending", "/api/list", "/api/new", "/api/chart/" + mint + "?tf=5m", "/api/check/" + mint]:
    t0 = time.time()
    with ThreadPoolExecutor(C) as ex:
        res = list(ex.map(hit, [path] * N))
    ms = sorted(r[1] for r in res)
    print(f"{path[:40]:40} n={N} c={C} {dict(Counter(r[0] for r in res))} p50={ms[N//2]:.0f} p95={ms[int(N*.95)]:.0f} max={ms[-1]:.0f}ms {N/(time.time()-t0):.0f} req/s")
