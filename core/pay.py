"""Verify a USDC payment on Solana from our own chain read (Helius), no processor, no account.

verify_usdc(signature, recipient, min_usdc, reference=None) -> dict with ok and the numbers it used.
Method: the transaction must be finalized and error-free; the recipient owner's USDC balance must rise by at least
min_usdc in that transaction (pre/post token balances); if a Solana Pay reference key is given it must be among the
transaction's accounts. Amounts are integers in USDC base units (6 decimals) until the final display.

usage: python3 core/pay.py <signature> <recipient> <min_usdc> [reference]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trust

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
RECEIVER = "Gn3vQAgda52M1PiEfxXXn7LqAsBtb6c68GZuhnswPYK2"


def _bal(entries, owner):
    return sum(int(b["uiTokenAmount"]["amount"]) for b in entries or []
               if b.get("owner") == owner and b.get("mint") == USDC)


def verify_usdc(signature, recipient, min_usdc, reference=None):
    need = round(min_usdc * 10**6)
    tx = trust.rpc("getTransaction", [signature, {"encoding": "jsonParsed", "commitment": "finalized",
                                                   "maxSupportedTransactionVersion": 0}])
    if tx is None:
        return {"ok": False, "why": "transaction not found or not finalized yet"}
    meta = tx["meta"]
    if meta.get("err") is not None:
        return {"ok": False, "why": "transaction failed on chain"}
    got = _bal(meta.get("postTokenBalances"), recipient) - _bal(meta.get("preTokenBalances"), recipient)
    keys = [k["pubkey"] if isinstance(k, dict) else k for k in tx["transaction"]["message"]["accountKeys"]]
    ref_ok = reference is None or reference in keys
    payer = next((k["pubkey"] for k in tx["transaction"]["message"]["accountKeys"] if isinstance(k, dict) and k.get("signer")), None)
    ok = got >= need and ref_ok
    why = "" if ok else ("reference key not in transaction" if got >= need else f"received {got / 10**6} USDC, need {need / 10**6}")
    return {"ok": ok, "received_usdc": got / 10**6, "needed_usdc": need / 10**6, "reference_checked": reference is not None,
            "slot": tx["slot"], "block_time": tx.get("blockTime"), "payer": payer, "why": why}


if __name__ == "__main__":
    a = sys.argv[1:]
    print(json.dumps(verify_usdc(a[0], a[1], float(a[2]), a[3] if len(a) > 3 else None), indent=1))
