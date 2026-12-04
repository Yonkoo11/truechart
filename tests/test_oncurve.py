import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import trust  # noqa: E402

A = trust._B58


def b58enc(raw):
    n, out = int.from_bytes(raw, "big"), ""
    while n:
        n, r = divmod(n, 58)
        out = A[r] + out
    return out


def pda(seed, program_raw):
    """Independent derivation: first bump (255 down) whose hash is off the curve, as Solana's find_program_address does."""
    for bump in range(255, -1, -1):
        h = hashlib.sha256(seed + bytes([bump]) + program_raw + b"ProgramDerivedAddress").digest()
        if not trust.on_curve(b58enc(h)):
            return b58enc(h)


class OnCurve(unittest.TestCase):
    def test_ordinary_wallets_are_on_curve(self):
        for w in ("Ga8HK6xH4w48sMXQfMn7wipJURCF7fXcK9SKKCEPLHxT", "3z2zKsArfpTrCkg7qFkebEpd7Ev7bWqbNkFNRmJWAi45"):
            self.assertTrue(trust.on_curve(w))

    def test_derived_addresses_are_off_curve_about_half_of_the_time(self):
        prog = bytes(range(32))
        off = sum(not trust.on_curve(b58enc(hashlib.sha256(bytes([i]) + prog).digest())) for i in range(200))
        self.assertTrue(70 < off < 130, off)  # random 32-byte strings: roughly half are off the curve

    def test_known_pool_authorities_are_off_curve_and_listed(self):
        for a in trust.KNOWN_VAULT_AUTHORITIES:
            self.assertFalse(trust.on_curve(a))

    def test_listed_authorities_match_their_program_seeds(self):
        dec = lambda a: sum(A.index(c) * 58 ** i for i, c in enumerate(reversed(a))).to_bytes(32, "big")
        for seed, prog in ((b"pool_authority", "dbcij3LWUppWqq96dh6gJWwBifmcGfLSB5D4DuSMaqN"),
                           (b"pool_authority", "cpamdpZCGKUy5JxQXB4dcpGPiikHawvSWAd6mEn1sGG"),
                           (b"vault_and_lp_mint_auth_seed", "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C")):  # gitleaks:allow (public Raydium program address)
            self.assertIn(pda(seed, dec(prog)), trust.KNOWN_VAULT_AUTHORITIES)

    def test_unknown_off_curve_holder_is_not_excluded(self):
        self.assertNotIn(b58enc(hashlib.sha256(b"someone elses escrow").digest()), trust.KNOWN_VAULT_AUTHORITIES)

    def test_garbage_is_kept_not_hidden(self):
        self.assertTrue(trust.on_curve("not-base58-0OIl"))


if __name__ == "__main__":
    unittest.main()
