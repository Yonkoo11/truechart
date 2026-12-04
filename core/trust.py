"""Trust check for one Solana token. Every field names its source: chain (Helius RPC), vendor (Solana Tracker) or derived.
Keys come from .env or the environment and are never printed."""
import base64, json, os, struct, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN_PROGRAMS = ("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")


def _env():
    try:
        for line in open(os.path.join(ROOT, ".env")):
            k, _, v = line.strip().partition("=")
            if k and v and not k.startswith("#"):
                os.environ.setdefault(k, v)
    except FileNotFoundError:
        pass


def _http(url, headers=None, body=None):
    req = urllib.request.Request(url, json.dumps(body).encode() if body else None, {"User-Agent": "Mozilla/5.0", **(headers or {})})
    return json.load(urllib.request.urlopen(req, timeout=40))


def rpc(method, params):
    _env()
    url = "https://mainnet.helius-rpc.com/?api-key=" + os.environ["HELIUS_API_KEY"]
    r = _http(url, {"Content-Type": "application/json"}, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    if "error" in r:
        raise RuntimeError(f"rpc {method}: {r['error'].get('message', '?')[:80]}")
    return r["result"]


_SPENT = {"day": None, "n": 0}


def vendor_budget():
    """Count vendor calls per UTC day (memory only) for monitoring. No limit unless VENDOR_DAILY_CAP is set: users are never cut off by default."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    if _SPENT["day"] != day:
        _SPENT.update(day=day, n=0)
    if os.environ.get("VENDOR_DAILY_CAP") and _SPENT["n"] >= int(os.environ["VENDOR_DAILY_CAP"]):
        raise OSError("vendor daily budget used")
    _SPENT["n"] += 1


def vendor_token(mint, tries=2):
    """Solana Tracker token record. A first read of a brand-new token often has price 0 and liquidity 0, so retry once."""
    _env()
    d = None
    for i in range(tries):
        for wait in (0, 1):  # vendor rate limit (429): one short retry, then give up so the chain-only fallback answers fast
            time.sleep(wait)
            vendor_budget()
            try:
                d = _http("https://data.solanatracker.io/tokens/" + mint, {"x-api-key": os.environ["SOLANATRACKER_API_KEY"]})
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or wait == 1:
                    raise
        if d["pools"] and max(p["liquidity"]["usd"] for p in d["pools"]) > 0:
            return d, i
        time.sleep(1.5)
    return d, tries - 1


def risky_extensions(info):
    """Token-2022 mint extensions that let someone other than the holder move, block or tax tokens. Shape from a live read of PYUSD (jsonParsed extensions list).
    Returns short plain descriptions; empty for a plain SPL mint."""
    out = []
    for e in info.get("extensions") or []:
        st, name = e.get("state") or {}, e.get("extension")
        if name == "permanentDelegate" and st.get("delegate"):
            out.append("a permanent delegate can move or burn any holder's tokens")
        elif name == "transferHook" and (st.get("programId") or st.get("authority")):
            out.append("a transfer hook can run another program on every transfer and block sells")
        elif name == "pausableConfig" and (st.get("authority") or st.get("paused")):
            out.append("transfers can be paused by an authority")
        elif name == "defaultAccountState" and st.get("state") == "frozen":
            out.append("new token accounts start frozen")
        elif name == "nonTransferable":
            out.append("tokens cannot be transferred")
        elif name == "transferFeeConfig":
            fees = [(st.get(k) or {}).get("transferFeeBasisPoints") for k in ("olderTransferFee", "newerTransferFee")]
            if any(not isinstance(f, int) for f in fees):
                out.append("transfer fee could not be read")  # fail closed on a shape we do not understand
            elif max(fees) >= 1000:
                out.append(f"{max(fees) / 100:g}% fee on every transfer")
            elif st.get("transferFeeConfigAuthority"):
                out.append("an authority can raise the transfer fee at any time")
    return out


def chain_mint(mint):
    info = rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}])["value"]["data"]["parsed"]["info"]
    return {"mint_authority": info["mintAuthority"], "freeze_authority": info["freezeAuthority"], "supply": int(info["supply"]), "decimals": info["decimals"],
            "risky_extensions": risky_extensions(info)}


def chain_holders(mint, exclude=None, max_pages=3):
    """Page 1 first (most coins end there); if it is full, the remaining pages are fetched at once."""
    from concurrent.futures import ThreadPoolExecutor
    get = lambda page: rpc("getTokenAccounts", {"mint": mint, "limit": 1000, "page": page})["token_accounts"]
    first = get(1)
    pages = [first]
    if len(first) >= 1000 and max_pages > 1:
        with ThreadPoolExecutor(max_pages - 1) as ex:
            pages += list(ex.map(get, range(2, max_pages + 1)))
    owners = {}
    for accts in pages:
        for a in accts:
            owners[a["owner"]] = owners.get(a["owner"], 0) + int(a["amount"])
        if len(accts) < 1000:
            return owners, False
    return owners, True


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_P, _D = 2**255 - 19, -121665 * pow(121666, 2**255 - 21, 2**255 - 19) % (2**255 - 19)


def on_curve(addr):
    """True if the address is a normal wallet key (a point on the ed25519 curve). Program-derived addresses (pool vault authorities, launchpad vaults, escrows) are off the curve:
    nobody holds a key for them, so they are not people who can sell. Unparseable input counts as on-curve (kept, not hidden)."""
    try:
        n = 0
        for ch in addr:
            n = n * 58 + _B58.index(ch)
        raw = n.to_bytes(32, "big")
    except (ValueError, OverflowError):
        return True
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    if y >= _P:
        return False
    u, v = (y * y - 1) % _P, (_D * y * y + 1) % _P
    return pow(u * pow(v, _P - 2, _P) % _P, (_P - 1) // 2, _P) in (0, 1)


KNOWN_VAULT_AUTHORITIES = {
    "HLnpSz9h2S4hiLQ43rnSD9XkcUThA7B8hQMKmDaiTLcC",  # Meteora DAMM v2 pool authority
    "FhVo3mqL8PW5pH5U2CN4XE33DokiyZnUwuGpH2hmHLuM",  # Meteora dynamic bonding curve pool authority
    "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1",  # Raydium AMM v4 authority
    "GpMZbSM2GgvTKHJirzeGfMFoaZ8UR2X7F4v8vHTvxFbL",  # Raydium CPMM authority
}


def holder_stats(owners, truncated, supply, exclude):
    held = sorted((a for o, a in owners.items() if a > 0 and o not in exclude), reverse=True)
    pct = lambda xs: round(100 * sum(xs) / supply, 2)
    return {"holders_on_chain": len(held), "truncated": truncated, "top1_pct": pct(held[:1]), "top10_pct": pct(held[:10]), "source": "chain"}


def pump_curve(addr):
    """pump.fun bonding curve: virtual and real reserves read straight from the account."""
    v = rpc("getAccountInfo", [addr, {"encoding": "base64"}])["value"]
    raw = base64.b64decode(v["data"][0])
    vt, vs, rt, rs, _, complete = struct.unpack_from("<QQQQQ?", raw, 8)
    return {"virtual_token": vt, "virtual_sol": vs, "real_token": rt, "real_sol": rs, "complete": complete, "source": "chain"}


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _b58(b):
    n, out = int.from_bytes(b, "big"), ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    return "1" * (len(b) - len(b.lstrip(b"\0"))) + out


DAMM_V2 = "cpamdpZCGKUy5JxQXB4dcpGPiikHawvSWAd6mEn1sGG"
WSOL = "So11111111111111111111111111111111111111112"


def meteora_v2(pool, mint):
    """Meteora DAMM v2 pool: vault addresses at bytes 232 and 264. Returns None unless the account is owned by the DAMM v2
    program and holds exactly one vault of the token and one of WSOL; the caller then reports 'undecodable'."""
    acct = rpc("getAccountInfo", [pool, {"encoding": "base64"}])["value"]
    if not acct or acct["owner"] != DAMM_V2:
        return None
    raw = base64.b64decode(acct["data"][0])
    side = {}
    for off in (232, 264):
        i = rpc("getAccountInfo", [_b58(raw[off:off + 32]), {"encoding": "jsonParsed"}])["value"]["data"]["parsed"]["info"]
        key = "token" if i["mint"] == mint else "sol" if i["mint"] == WSOL else None
        if key is None or key in side:
            return None
        side[key] = i["tokenAmount"]["uiAmount"]
    return {"sol_side": side["sol"], "token_side": side["token"], "source": "chain"}


def cp_impact(sol, tok, sol_in=0.5):
    """Price impact of a buy on a constant-product pool; approximate for DAMM v2 (dynamic fees ignored)."""
    if not sol or not tok or sol < 0.1:
        return None  # pool holds under 0.1 SOL: a 0.5 SOL buy cannot be priced, see S_thin
    out = tok - sol * tok / (sol + sol_in)
    return {"buy_sol": sol_in, "price_impact_pct": round(100 * ((sol_in / out) / (sol / tok) - 1), 2), "source": "derived", "approximate": True}


def buy_cost(curve, decimals, sol_in=0.5, fee=0.01):
    """Constant-product buy then immediate sell back on the virtual reserves; loss includes the 1% fee each way."""
    x, y = curve["virtual_sol"] / 1e9, curve["virtual_token"] / 10 ** decimals
    k, net = x * y, sol_in * (1 - fee)
    tokens = y - k / (x + net)
    x2, y2 = x + net, y - tokens
    back = (x2 - k / (y2 + tokens)) * (1 - fee)
    return {"buy_sol": sol_in, "price_impact_pct": round(100 * ((net / tokens) / (x / y) - 1), 2) if tokens else None, "round_trip_loss_pct": round(100 * (1 - back / sol_in), 2), "assumes_fee_pct": 100 * fee, "source": "derived"}


def jup_depth(mint, sol_in=0.5):
    """Price impact of a real 0.5 SOL buy as Jupiter would route it. Independent of the vendor's liquidity figure, so it covers pool types we cannot decode.
    None when Jupiter has no route or is down: the check then says nothing rather than guessing."""
    url = ("https://lite-api.jup.ag/swap/v1/quote?inputMint=So11111111111111111111111111111111111111112&outputMint=" + mint
           + "&amount=" + str(int(sol_in * 1e9)) + "&slippageBps=50")
    try:
        q = _http(url)
        return {"buy_sol": sol_in, "price_impact_pct": round(100 * float(q["priceImpactPct"]), 2), "source": "jupiter quote"}
    except (OSError, ValueError, KeyError, TypeError):
        return None


DEPTH_MAX_IMPACT = 25.0  # exploratory: a 0.5 SOL buy that moves the price this far means the pool cannot take a small trade


def real_sol(res):
    r = res.get("reserves", {})
    if "real_sol" in r:
        return r["real_sol"] / 1e9
    return r.get("sol_side")


def flags(auth, hold, liq_usd, vol24, sol=None, clus=None, exe=None):
    import cluster  # late: cluster imports trust
    out = []
    if exe and exe.get("source") == "jupiter quote" and exe["price_impact_pct"] >= DEPTH_MAX_IMPACT:
        out.append({"code": "S_depth", "evidence": f"a {exe['buy_sol']} SOL buy moves the price {exe['price_impact_pct']:g}% on the best route (exploratory, not in the pre-registered set)", "source": "jupiter"})
    if sol is not None and sol < 1:
        out.append({"code": "S_thin", "evidence": f"only {sol:.4f} real SOL in the pool (exploratory, not in the pre-registered set)", "source": "chain"})
    if auth["mint_authority"] or auth["freeze_authority"]:
        out.append({"code": "S_auth", "evidence": "mint or freeze authority still set", "source": "chain"})
    for why in auth.get("risky_extensions") or []:
        out.append({"code": "S_ext", "evidence": why, "source": "chain"})
        break  # one flag; the full list stays in authorities.risky_extensions
    if hold and hold["top10_pct"] > 50:
        out.append({"code": "S_conc", "evidence": f"top 10 wallets hold {hold['top10_pct']}% (pool excluded)", "source": "chain"})
    if hold and hold["holders_on_chain"] < 100:
        out.append({"code": "S_few", "evidence": f"{hold['holders_on_chain']} holders", "source": "chain"})
    if 0 < liq_usd < 50000 and vol24 > 50 * liq_usd:
        out.append({"code": "S_hollow", "evidence": f"24h volume {vol24 / liq_usd:.0f}x liquidity", "source": "vendor"})
    for c in (clus or {}).get("clusters", []):
        if cluster.flag(c):
            out.append({"code": "S_cluster", "evidence": f"{c['wallets']} top holders ({c['supply_pct']}% of supply) were funded by one wallet {c['funder'][:6]}..., all within {c['funded_within_s']}s of each other. That wallet is not a high-volume exchange-like wallet (exploratory; exchange funding not fully ruled out)", "source": "chain"})
            break
    return out


def market_info(d, pool):
    """The market columns of a vendor token record (same shape in the trending list and a single lookup). Every field may be None."""
    ev, tx, tk = d.get("events") or {}, pool.get("txns") or {}, d.get("token") or {}
    ch = lambda w: (ev.get(w) or {}).get("priceChangePercentage")  # noqa: E731
    img = tk.get("image")
    link = lambda u: u if isinstance(u, str) and u.startswith("https://") and len(u) < 300 else None  # noqa: E731
    return {"mcap": (pool.get("marketCap") or {}).get("usd"), "h5m": ch("5m"), "h1": ch("1h"), "h6": ch("6h"), "h24": ch("24h"),
            "volume": tx.get("volume24h"), "txns": tx.get("total"), "buys": tx.get("buys"), "sells": tx.get("sells"), "holders": d.get("holders"),
            "bundle_pct": (((d.get("risk") or {}).get("bundlers")) or {}).get("totalPercentage"),
            "image": img if isinstance(img, str) and img.startswith("http") and len(img) < 400 else "", "name": (tk.get("name") or "")[:40],
            "twitter": link(tk.get("twitter")), "website": link(tk.get("website")), "telegram": link(tk.get("telegram")),
            "age_s": max(0, int(time.time()) - int(pool["createdAt"] / 1000)) if pool.get("createdAt") else None}


def check(mint, record=None):
    """record: a vendor token record already in hand (the trending list rows have the same shape), so no new vendor call is made."""
    import cluster  # late: cluster imports trust
    _env()
    os.environ["SOLANATRACKER_API_KEY"]  # a missing key is a setup error: fail loudly, never fall back
    from concurrent.futures import ThreadPoolExecutor
    ex = ThreadPoolExecutor(2)  # the chain reads do not depend on the vendor, so they run while it answers
    f_mint, f_hold = ex.submit(chain_mint, mint), ex.submit(chain_holders, mint, None)
    try:
        d, retries = (record, 0) if record else vendor_token(mint)
        pool = max(d["pools"], key=lambda p: p["liquidity"]["usd"])
    except (OSError, ValueError, KeyError, TypeError):  # vendor down (HTTP/network/timeout), out of credits, bad reply, or coin not indexed
        ex.shutdown(wait=False)
        return check_chain_only(mint)  # the chain-read checks still run; the result says chain_only
    auth, curve_addr = f_mint.result(), pool.get("curve")
    exclude = {pool["poolId"], curve_addr} - {None}
    owners, trunc = f_hold.result()
    ex.shutdown(wait=False)
    programs = {o for o, a in owners.items() if a > 0 and o in KNOWN_VAULT_AUTHORITIES}  # only authorities of known pool programs; any other off-curve holder stays counted (a rugger can park supply in their own program's PDA)
    exclude |= programs
    hold = holder_stats(owners, trunc, auth["supply"], exclude)
    hold["program_held_pct"] = round(100 * sum(owners[o] for o in programs) / auth["supply"], 2)
    hold["unknown_program_pct"] = round(100 * sum(a for o, a in owners.items() if a > 0 and o not in exclude and not on_curve(o)) / auth["supply"], 2)
    res = {"mint": mint, "symbol": d["token"]["symbol"], "market": pool["market"], "authorities": auth, "holders": hold,
           "vendor": {"liquidity_usd": pool["liquidity"]["usd"], "price_usd": pool["price"]["usd"], "holders": d.get("holders"), "volume24h": (pool.get("txns") or {}).get("volume24h", 0), "zero_retries": retries, **market_info(d, pool)}}
    if curve_addr:
        c = pump_curve(curve_addr)
        usd_per_sol = pool["price"]["usd"] / pool["price"]["quote"] if pool["price"]["quote"] else 0
        res["reserves"] = {**c, "real_sol_usd": round(c["real_sol"] / 1e9 * usd_per_sol, 2)}
        if c["virtual_token"] and c["virtual_sol"] and not c["complete"]:
            res["executable"] = buy_cost(c, auth["decimals"])
        else:
            res["reserves"]["note"] = "curve finished or empty; token trades on another pool"
    elif pool["market"] == "meteora-dyn-v2" and pool["poolId"] != mint:
        m = meteora_v2(pool["poolId"], mint)
        if m:
            res["reserves"], res["executable"] = m, cp_impact(m["sol_side"], m["token_side"])
        else:
            res["reserves"] = {"note": "undecodable: pool failed program/vault checks; liquidity is the vendor's figure"}
            res["executable"] = jup_depth(mint)
    else:
        res["reserves"] = {"note": f"reserves not decoded for market {pool['market']}; liquidity is the vendor's figure"}
        res["executable"] = jup_depth(mint)
    top = sorted(((o, a) for o, a in owners.items() if a > 0 and o not in exclude), key=lambda x: -x[1])
    res["top_holders"] = [{"wallet": o, "pct": round(100 * a / auth["supply"], 2)} for o, a in top[:10]]
    try:
        res["clusters"] = cluster.clusters(top, auth["supply"])
    except Exception:
        res["clusters"] = None  # cluster read failed: said, not guessed
    res["flags"] = flags(auth, hold, pool["liquidity"]["usd"], res["vendor"]["volume24h"], real_sol(res), res["clusters"], res.get("executable"))
    return res


def check_chain_only(mint):
    """Authorities, holders and same-funder clusters from the chain alone. The pool is not identified, so off-curve holders (pool and launchpad vaults)
    are left out of the holder numbers and reported as pool_unidentified_pct; liquidity and volume checks cannot run and are said not to have run."""
    import cluster  # late: cluster imports trust
    auth = chain_mint(mint)
    owners, trunc = chain_holders(mint, set())
    vaults = {o for o, a in owners.items() if a > 0 and (o in KNOWN_VAULT_AUTHORITIES or not on_curve(o))}
    hold = holder_stats(owners, trunc, auth["supply"], vaults)
    hold["pool_unidentified_pct"] = round(100 * sum(owners[o] for o in vaults) / auth["supply"], 2)
    top = sorted(((o, a) for o, a in owners.items() if a > 0 and o not in vaults), key=lambda x: -x[1])
    res = {"mint": mint, "symbol": None, "market": None, "authorities": auth, "holders": hold, "vendor": {},
           "reserves": {"note": "pool not read: market data source unavailable"}, "chain_only": True,
           "top_holders": [{"wallet": o, "pct": round(100 * a / auth["supply"], 2)} for o, a in top[:10]]}
    try:
        res["clusters"] = cluster.clusters(top, auth["supply"])
    except Exception:
        res["clusters"] = None
    res["flags"] = flags(auth, hold, 0, 0, None, res["clusters"])
    return res


if __name__ == "__main__":
    import sys
    print(json.dumps(check(sys.argv[1]), indent=1))
