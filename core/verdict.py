"""One-word verdict from a trust.check (Solana) or near_trust.check (NEAR) result. Rule is exploratory, see ai/BACKTEST-PREREG.md.
Solana: Risky = S_auth|S_ext|S_conc|S_hollow|S_cluster (S_cluster exploratory), Thin = S_thin|S_few, else Clear. NEAR: Risky = N_keys, else Unverified (pool depth and
creator history are not read, so NEAR never gets Clear). Returns (word, short reason)."""
import re

RISKY, THIN = {"S_auth", "S_ext", "S_conc", "S_hollow", "S_cluster"}, {"S_thin", "S_few", "S_depth"}
WHY = {"S_auth": "authority still set", "S_ext": "token program extension lets someone move, block or tax tokens", "S_conc": "top 10 hold over half", "S_hollow": "volume far above liquidity", "S_cluster": "top holders funded by one wallet",
       "S_thin": "under 1 SOL in the pool", "S_few": "under 100 holders", "S_depth": "a small buy would move the price a lot"}
SOL_MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
NEAR_ID = re.compile(r"(?=.{2,64}$)[a-z0-9]+(?:[-_.][a-z0-9]+)*")


def chain_of(addr):
    if SOL_MINT.fullmatch(addr):
        return "solana"
    if NEAR_ID.fullmatch(addr) and ("." in addr or addr.endswith("near") or len(addr) == 64):
        return "near"
    return None


def solana(t):
    if not t or t.get("status"):
        return None, ""
    codes = [f["code"] for f in t.get("flags", [])]
    for c in codes:
        if c in RISKY:
            return "Risky", WHY[c]
    if (t.get("holders") or {}).get("truncated"):  # over 3,000 holder accounts: we read an unordered part, and the backtest excluded these coins (ai/RUG-PREREG.md)
        return "Unverified", "more than 3,000 holders, so only part of the holder list was read and concentration was not fully judged"
    if t.get("chain_only") and not any(c in RISKY for c in codes):
        thin = [WHY[c] for c in codes if c in THIN and c in WHY]
        un = (t.get("holders") or {}).get("pool_unidentified_pct") or 0
        msg = "no red flag in authorities or funders; pool depth and volume could not be read right now"
        if un >= 5:
            msg += f"; {un:g}% of supply sits in wallets nobody holds a key for, so holder concentration was not judged"
        if thin:
            msg += "; " + "; ".join(thin)
        return "Unverified", msg
    for c in codes:
        if c in THIN:
            real = (t.get("reserves") or {}).get("real_sol_usd")
            if c == "S_thin" and real is not None:
                return "Thin", (f"only ${real:,.0f} of real SOL in the pool" if real >= 1 else "almost no real SOL in the pool")
            return "Thin", WHY[c]
    return "Clear", ""


def near(t):
    if not t or t.get("status"):
        return None, ""
    if any(f["code"] == "N_keys" for f in t.get("flags", [])):
        return "Risky", "a key on the contract can still redeploy it"
    return "Unverified", "no red flag in keys; pool depth and creator history not read"
