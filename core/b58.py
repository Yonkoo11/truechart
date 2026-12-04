"""Base58 (Bitcoin alphabet) for Solana addresses. No dependency."""
import os

ALPHA = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def decode(s):
    n = 0
    for ch in s:
        n = n * 58 + ALPHA.index(ch)
    pad = len(s) - len(s.lstrip("1"))
    return b"\0" * pad + n.to_bytes((n.bit_length() + 7) // 8, "big")


def encode(b):
    n, out = int.from_bytes(b, "big"), ""
    while n:
        n, m = divmod(n, 58)
        out = ALPHA[m] + out
    return "1" * (len(b) - len(b.lstrip(b"\0"))) + out


def is_address(s):
    """True if s is a base58 string that decodes to exactly 32 bytes."""
    try:
        return isinstance(s, str) and 32 <= len(s) <= 44 and len(decode(s)) == 32
    except ValueError:
        return False


def new_reference():
    """A fresh random 32-byte key used as a Solana Pay reference (never signs, never holds funds)."""
    return encode(os.urandom(32))
