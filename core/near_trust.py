"""Trust check for one native NEAR token (NEP-141 contract), from the chain only, through a free public RPC.
What it reads: full-access keys on the contract account (a holder of one can redeploy the contract), and the exported
function names in the contract's WebAssembly (a mint or upgrade function means supply or code can still change).
Verdict use: N_keys is the rug signal for a memecoin. N_conc is informational for the same reason (mpDAO and Rhea hit 99% and 86% in top 10, all DAO treasuries, lockups and staking contracts). N_mint and N_upgrade are informational: issuer-run assets (bridged ETH/BTC, USDT, stNEAR) legitimately have them, so they must not turn a coin Risky on their own.
Holder concentration comes from FastNEAR's top-100 list over the chain's total supply. It does NOT read yet: holder count, pool depth, creator history. The result says so in `not_checked`,
so a coin is never called Clear on the strength of two checks. Source of every field: chain."""
import base64
import json
import urllib.request

RPC = "https://rpc.mainnet.fastnear.com"
MINT_FNS = {"ft_mint", "mint", "mint_tokens", "ft_mint_to"}
UPGRADE_FNS = {"upgrade", "upgrade_contract", "update_contract", "deploy_contract"}  # "migrate" left out: 3 of 26 real tokens export it with no upgrade function


def rpc_query(params):
    req = urllib.request.Request(RPC, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "query", "params": params}).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    r = json.load(urllib.request.urlopen(req, timeout=60))
    return r.get("result")  # None when the account does not exist or has no code


def _leb(b, i):
    n = shift = 0
    while True:
        n |= (b[i] & 0x7F) << shift
        i += 1
        if not b[i - 1] & 0x80:
            return n, i
        shift += 7


def wasm_exports(w):
    """Names of exported functions (section 7 of a WebAssembly module). Raises ValueError if it is not wasm."""
    if w[:4] != b"\0asm":
        raise ValueError("not a wasm module")
    i = 8
    while i < len(w):
        sid, (size, j) = w[i], _leb(w, i + 1)
        if sid == 7:
            count, k = _leb(w, j)
            out = []
            for _ in range(count):
                ln, k = _leb(w, k)
                name, kind = w[k:k + ln].decode(), w[k + ln]
                out.append(name) if kind == 0 else None
                k = _leb(w, k + ln + 1)[1]
            return out
        i = j + size
    return []


ACCOUNT = __import__("re").compile(r"(?=.{2,64}$)[a-z0-9]+(?:[-_.][a-z0-9]+)*")
_CACHE = {}


def cached_check(account, ttl=120):
    """check() behind a short cache so one account cannot cost an RPC fan-out per request. Raises ValueError on a bad account id."""
    if not ACCOUNT.fullmatch(account):
        raise ValueError("not a NEAR account id")
    hit = _CACHE.get(account)
    if hit and __import__("time").time() - hit[0] < ttl:
        return hit[1]
    if len(_CACHE) > 500:
        _CACHE.clear()
    r = _CACHE[account] = (__import__("time").time(), check(account))
    return r[1]


# Accounts that hold tokens for others (DEX pool, intents escrow, bridge, farm contracts): left out of the ranking, kept in the supply.
CUSTODIANS = {"v2.ref-finance.near", "intents.near", "omni.bridge.near"}
CUSTODIAN_SUFFIX = (".ref-labs.near",)


def holders(account):
    """Concentration from FastNEAR's top-100 list over the chain's own ft_total_supply. Holder COUNT is not available from it."""
    req = urllib.request.Request(f"https://api.fastnear.com/v1/ft/{account}/top", headers={"User-Agent": "Mozilla/5.0"})
    top = json.load(urllib.request.urlopen(req, timeout=30))["accounts"]
    r = rpc_query({"request_type": "call_function", "finality": "final", "account_id": account, "method_name": "ft_total_supply", "args_base64": ""})
    supply = int(json.loads(bytes(r["result"])))
    return holder_stats(top, supply)  # may be None


def holder_stats(top, supply):
    """None when the numbers cannot be right (supply missing, or listed balances add up to more than the supply): the caller then reports holders as not checked."""
    total = sum(int(a["balance"]) for a in top)
    if supply <= 0 or total > supply:
        return None
    is_cust = lambda a: a["account_id"] in CUSTODIANS or a["account_id"].endswith(CUSTODIAN_SUFFIX)
    bal = sorted((int(a["balance"]) for a in top if not is_cust(a)), reverse=True)
    cust = sum(int(a["balance"]) for a in top if is_cust(a))
    pct = lambda xs: round(100 * sum(xs) / supply, 2)
    return {"top1_pct": pct(bal[:1]), "top10_pct": pct(bal[:10]), "ranked": len(bal), "custodian_pct": pct([cust]),
            "excluded": "DEX pool, intents escrow, bridge, farm contracts: their share is custodian_pct, owners not resolved",
            "source": "vendor (FastNEAR top 100) over chain supply"}


def check(account):
    acct = rpc_query({"request_type": "view_account", "finality": "final", "account_id": account})
    if acct is None:
        return {"account": account, "status": "no such account", "flags": []}
    if acct["code_hash"] == "11111111111111111111111111111111":
        return {"account": account, "status": "no contract deployed here", "flags": []}
    keys = rpc_query({"request_type": "view_access_key_list", "finality": "final", "account_id": account})["keys"]
    full = sum(1 for k in keys if k["access_key"]["permission"] == "FullAccess")
    code = rpc_query({"request_type": "view_code", "finality": "final", "account_id": account})
    fns = set(wasm_exports(base64.b64decode(code["code_base64"])))
    try:
        hold = holders(account)
    except Exception:
        hold = None  # holder source down: say so, never guess
    return {"account": account, "code_hash": acct["code_hash"], "full_access_keys": full, "mint_functions": sorted(fns & MINT_FNS),
            "upgrade_functions": sorted(fns & UPGRADE_FNS), "holders": hold, "flags": flags(full, fns, hold),
            "checked": ["contract keys", "exported functions"] + (["top holders"] if hold else []),
            "not_checked": ([] if hold else ["holders"]) + ["holder count", "pool depth", "creator history"], "source": "chain"}


def flags(full, fns, hold=None):
    out = []
    if full:
        out.append({"code": "N_keys", "evidence": f"{full} full-access key(s) on the contract: a key holder can redeploy it", "source": "chain"})
    if fns & MINT_FNS:
        out.append({"code": "N_mint", "evidence": "contract exports a mint function; who may call it is not checked", "source": "chain"})
    if fns & UPGRADE_FNS:
        out.append({"code": "N_upgrade", "evidence": "contract exports an upgrade function; who may call it is not checked", "source": "chain"})
    if hold and hold["top10_pct"] + hold["custodian_pct"] > 50:
        out.append({"code": "N_conc", "evidence": f"top 10 wallets hold {hold['top10_pct']}% and pools, escrow or bridges another {hold['custodian_pct']}% (owners not resolved); treasuries, lockups and staking contracts are not told apart from people", "source": "vendor"})
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(check(sys.argv[1]), indent=1))
