"""Same-funder clusters among a token's top holders, read from the chain (Helius getTransactionsForAddress, oldest first).
For each top holder wallet: the first transaction that raised its SOL balance, and who paid for it (the funder).
Wallets that share a funder are one cluster; the share of supply they hold is reported with the funder address so anyone can check it.
Limits, stated in the result: a funder can be an exchange hot wallet or a faucet-like service (unrelated buyers look linked);
funding through a chain of hops is not followed; only the top N holders are read."""
import time
from concurrent.futures import ThreadPoolExecutor

import trust

TOP_N = 20
WORKERS = 20  # one wave for the 20 funder lookups; measured 3.6-4.4s per check with 5 workers
MIN_CLUSTER = 3
TIGHT_S = 600  # wallets funded within 10 minutes of each other
BUSY_SPAN_S = 86400  # funder made 1000 transactions inside one day: a service or exchange, not a person


_FUND = {}  # wallet -> (stored_at, result); a found funding never changes, so it is kept 24h; "nothing found" may be a lagging node, so it is kept 10 min
_BUSY = {}  # (funder, funded_at) -> (stored_at, bool); volume can change, so 1h
CACHE_MAX = 20000
FOUND_TTL, MISS_TTL, BUSY_TTL = 86400, 600, 3600


def _get(cache, key, ttl):
    hit = cache.get(key)
    return hit[1] if hit and time.time() - hit[0] < ttl else None


def _put(cache, key, val):
    if len(cache) > CACHE_MAX:
        cache.clear()
    cache[key] = (time.time(), val)


def first_funding(wallet):
    hit = _get(_FUND, wallet, FOUND_TTL)
    if hit is not None and (hit != (None, None) or _get(_FUND, wallet, MISS_TTL) is not None):
        return hit
    out = _first_funding(wallet)  # a failed read raises before caching
    _put(_FUND, wallet, out)
    return out


def _first_funding(wallet):
    r = trust.rpc("getTransactionsForAddress", [wallet, {"sortOrder": "asc", "limit": 5, "transactionDetails": "full",
                                                          "encoding": "jsonParsed", "maxSupportedTransactionVersion": 2}])
    return funder_from(wallet, r["data"])


def _transfers(tx):
    """{destination: [sources]} of system transfers/createAccount in one transaction, from parsed instructions (top level and inner)."""
    ins = list(tx["transaction"]["message"].get("instructions", []))
    for inner in (tx["meta"].get("innerInstructions") or []):
        ins += inner.get("instructions", [])
    into = {}
    for g in ins:
        p = g.get("parsed") if isinstance(g, dict) else None
        if not isinstance(p, dict) or g.get("program") != "system":
            continue
        info = p.get("info", {})
        if p.get("type") in ("transfer", "transferWithSeed"):
            dst = info.get("destination")
        elif p.get("type") in ("createAccount", "createAccountWithSeed"):
            dst = info.get("newAccount")
        else:
            continue
        if dst and info.get("source"):
            into.setdefault(dst, []).append(info["source"])
    return into


def _root_source(tx, wallet, hops=5):
    """Follow the transfers into `wallet` back through hop accounts funded in the same transaction to the account that started the chain.
    None if any step has several sources (ambiguous: not guessed)."""
    into, node = _transfers(tx), wallet
    for _ in range(hops):
        src = set(into.get(node, [])) - {node}
        if len(src) != 1:
            return None if node == wallet else node
        node = src.pop()
    return node


def funder_from(wallet, txs):
    """(funder, block_time) of the first transaction in which `wallet` received SOL, or (None, None).
    The funder is where the SOL came from, found by following the system transfers into the wallet back through hop accounts in the same transaction; the fee payer is not used (a relayer can pay fees for someone else)."""
    for tx in txs:
        keys = [k["pubkey"] if isinstance(k, dict) else k for k in tx["transaction"]["message"]["accountKeys"]]
        if wallet not in keys or tx["meta"].get("err") is not None:
            continue
        i = keys.index(wallet)
        if tx["meta"]["postBalances"][i] > tx["meta"]["preBalances"][i]:
            root = _root_source(tx, wallet)
            return (root, tx.get("blockTime")) if root else (None, None)  # received SOL but no single traceable source: not guessed
    return None, None


MIN_FUNDER_AGE_S = 30 * 86400  # a service wallet predates the funding by a long time; a throwaway made for the bundle does not


def busy(funder, funded_at=None):
    """High-volume wallet that may be an exchange or service: 1000 signatures inside a day AND active for 30+ days before it funded these holders.
    The age test stops an attacker from exempting a fresh funder just by spamming transactions."""
    sigs = trust.rpc("getSignaturesForAddress", [funder, {"limit": 1000}])
    ts = [g["blockTime"] for g in sigs if g.get("blockTime")]
    if not (len(sigs) >= 1000 and ts and max(ts) - min(ts) <= BUSY_SPAN_S):
        return False
    if funded_at is None:
        return False
    first = trust.rpc("getTransactionsForAddress", [funder, {"sortOrder": "asc", "limit": 1, "transactionDetails": "signatures"}])["data"]
    return bool(first) and bool(first[0].get("blockTime")) and funded_at - first[0]["blockTime"] >= MIN_FUNDER_AGE_S


def flag(c):
    """A cluster counts as a bundle signal only if it was funded within minutes, by a wallet that is not a high-volume service, and is big (5+ wallets or 10%+ of supply). Exploratory."""
    return c["tight"] and not c["funder_busy"] and (c["wallets"] >= 5 or c["supply_pct"] >= 10)


def clusters(top, supply, funder_of=first_funding, busy_of=None):
    """top: [(wallet, amount)] largest first. Returns the clusters (funder with >= MIN_CLUSTER holders) and how many wallets were read."""
    by = {}
    read = 0
    unattributed = 0  # read fine but no single traceable SOL source

    def one(wa):
        try:
            return wa, funder_of(wa[0])
        except Exception:
            return wa, None  # unreadable: counted in wallets_read, never guessed

    with ThreadPoolExecutor(WORKERS) as ex:
        results = list(ex.map(one, top[:TOP_N]))
    for (wallet, amount), res in results:
        if res is None:
            continue
        read += 1
        f, t = res
        if f:
            by.setdefault(f, []).append((wallet, amount, t))
        else:
            unattributed += 1
    out = []
    for f, ws in by.items():
        if len(ws) >= MIN_CLUSTER:
            out.append({"funder": f, "members": [w for w, _, _ in ws], "wallets": len(ws), "supply_pct": round(100 * sum(a for _, a, _ in ws) / supply, 2),
                        "funded_within_s": (max(t for *_, t in ws if t) - min(t for *_, t in ws if t)) if all(t for *_, t in ws) else None})
    for c in out:
        ft = [t for *_, t in by[c["funder"]] if t]
        if busy_of is not None:
            c["funder_busy"] = busy_of(c["funder"])
        else:
            key = (c["funder"], min(ft) if ft else None)
            b = _get(_BUSY, key, BUSY_TTL)
            if b is None:
                b = busy(*key)
                _put(_BUSY, key, b)
            c["funder_busy"] = b
        c["tight"] = c["funded_within_s"] is not None and c["funded_within_s"] <= TIGHT_S
    out.sort(key=lambda c: -c["supply_pct"])
    return {"clusters": out, "wallets_read": read, "of": min(TOP_N, len(top)), "unattributed": unattributed, "source": "chain",
            "not_followed": "multi-hop funding; funder may be an exchange or service"}
