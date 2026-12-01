"""NEAR Intents 1Click client: take ZEC and settle as USDC on Solana in our wallet. Public endpoints, no account, no API key.
Raw source: https://1click.chaindefuser.com/docs/v0/openapi.yaml (read 2026-11-29). We never trust the API's word that money
arrived: the caller re-reads the delivery transaction on Solana with pay.verify_usdc.
Privacy: the quote request carries the order's amount, our wallet and the payer's refund address; nothing else."""
import json
import re
import time
import urllib.error
import urllib.request

BASE = "https://1click.chaindefuser.com/v0"
ZEC = "nep141:zec.omft.near"
USDC_SOL = "nep141:sol-5ce3bf3a31af18be40ba30f721101b4341690186.omft.near"
# transparent (t1/t3), unified (u1) or sapling (zs1) address; the service does the strict check
ZEC_ADDR = re.compile(r"^(t[13][1-9A-HJ-NP-Za-km-z]{33}|u1[a-z0-9]{60,400}|zs1[a-z0-9]{70,90})$")


class IntentsError(Exception):
    """The swap service said no or could not be reached; message is safe to show."""


def _call(path, body=None):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=30))
    except urllib.error.HTTPError as e:
        try:
            msg = str(json.loads(e.read()).get("message", ""))[:120]
        except Exception:
            msg = ""
        raise IntentsError(msg or f"swap service error {e.code}")
    except Exception:
        raise IntentsError("swap service unreachable, try again")


def quote(amount_micro, refund_to, recipient, deadline_ts):
    """Real quote (not dry): exact USDC out, so the payer sends the ZEC the service names. Returns the full response."""
    if not ZEC_ADDR.match(refund_to or ""):
        raise IntentsError("enter a Zcash address for refunds (starts with t1, t3, u1 or zs1)")
    return _call("/quote", {
        "dry": False, "swapType": "EXACT_OUTPUT", "slippageTolerance": 100, "originAsset": ZEC, "depositType": "ORIGIN_CHAIN",
        "destinationAsset": USDC_SOL, "amount": str(amount_micro), "refundTo": refund_to, "refundType": "ORIGIN_CHAIN",
        "recipient": recipient, "recipientType": "DESTINATION_CHAIN",
        "deadline": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(deadline_ts))})


def status(deposit_address):
    return _call("/status?depositAddress=" + urllib.request.quote(deposit_address, safe=""))


def delivery_hashes(st):
    """Solana transaction signatures the service says paid us; only meaningful once status is SUCCESS."""
    if st.get("status") != "SUCCESS":
        return []
    return [t["hash"] for t in (st.get("swapDetails") or {}).get("destinationChainTxHashes") or []]
