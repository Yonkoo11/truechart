"""Creator history for one mint.

Discovery of the creator wallet and its earlier mints comes from RugCheck's public
report (terms page not readable on 2026-11-28, so treat as a lookup, not a data feed).
Every claim we show is re-read by core/trust.py on the earlier mints, so the verdict
rests on our own chain and vendor reads, not on RugCheck's label.

usage: python3 core/creator.py <mint>
"""
import json
import subprocess
import sys
import urllib.request

RC = "https://api.rugcheck.xyz/v1/tokens/{}/report"
TRUST = __file__.replace("creator.py", "trust.py")
MAX_PRIOR = 12


def get_report(mint):
    with urllib.request.urlopen(RC.format(mint), timeout=30) as r:
        return json.load(r)


def trust(mint):
    p = subprocess.run([sys.executable, TRUST, mint], capture_output=True, text=True, timeout=90)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None


def is_dead(t):
    """No 24h volume and fewer than 60 holders on chain. Exploratory, not pre-registered."""
    if not t:
        return None
    vol = (t.get("vendor") or {}).get("volume24h")
    holders = (t.get("holders") or {}).get("holders_on_chain")
    if vol is None or holders is None:
        return None
    return vol == 0 and holders < 60


def insider_share(report):
    total = report.get("token", {}).get("supply") or 0
    nets = report.get("insiderNetworks") or []
    held = sum(n.get("currentHolding", 0) for n in nets)
    return {
        "networks": len(nets),
        "accounts": sum(n.get("activeAccounts", 0) for n in nets),
        "pct_of_supply": round(100 * held / total, 2) if total else None,
        "source": "rugcheck",
    }


def run(mint):
    rep = get_report(mint)
    prior = [c["mint"] for c in (rep.get("creatorTokens") or [])][:MAX_PRIOR]
    checked = [(m, is_dead(trust(m))) for m in prior]
    known = [d for _, d in checked if d is not None]
    return {
        "mint": mint,
        "creator": rep.get("creator"),
        "prior_listed": len(prior),
        "prior_checked": len(known),
        "prior_dead": sum(1 for d in known if d),
        "prior_listing_source": "rugcheck",
        "dead_rule": "volume24h==0 and chain holders<60 (exploratory)",
        "insiders": insider_share(rep),
        "unreadable": [m for m, d in checked if d is None],
    }


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), indent=1))
