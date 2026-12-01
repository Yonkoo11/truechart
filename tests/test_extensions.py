import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
import trust  # noqa: E402
import verdict  # noqa: E402

D = "2u1tszSeqZ3qBWF3uNGPFc8TzMk2tdiwknnRMWGWjGWH"  # shape copied from a live read of PYUSD's mint


class Ext(unittest.TestCase):
    def test_plain_mint(self):
        self.assertEqual(trust.risky_extensions({}), [])
        self.assertEqual(trust.risky_extensions({"extensions": [{"extension": "metadataPointer", "state": {"authority": D}}]}), [])

    def test_permanent_delegate(self):
        r = trust.risky_extensions({"extensions": [{"extension": "permanentDelegate", "state": {"delegate": D}}]})
        self.assertEqual(len(r), 1)
        self.assertEqual(trust.risky_extensions({"extensions": [{"extension": "permanentDelegate", "state": {"delegate": None}}]}), [])

    def test_hook_pause_frozen(self):
        for e in ({"extension": "transferHook", "state": {"programId": D}}, {"extension": "pausableConfig", "state": {"authority": D}},
                  {"extension": "defaultAccountState", "state": {"state": "frozen"}}):
            self.assertEqual(len(trust.risky_extensions({"extensions": [e]})), 1)
        self.assertEqual(trust.risky_extensions({"extensions": [{"extension": "transferHook", "state": {"programId": None}}]}), [])

    def test_fee_threshold(self):
        fee = lambda b: {"extensions": [{"extension": "transferFeeConfig", "state": {"olderTransferFee": {"transferFeeBasisPoints": b}, "newerTransferFee": {"transferFeeBasisPoints": b}}}]}
        self.assertEqual(trust.risky_extensions(fee(999)), [])
        self.assertEqual(trust.risky_extensions(fee(1000)), ["10% fee on every transfer"])

    def test_review_cases(self):
        fee = lambda o, n, auth=None: {"extensions": [{"extension": "transferFeeConfig", "state": {"olderTransferFee": {"transferFeeBasisPoints": o},
                                                                                                    "newerTransferFee": {"transferFeeBasisPoints": n}, "transferFeeConfigAuthority": auth}}]}
        self.assertEqual(trust.risky_extensions(fee(2500, 0)), ["25% fee on every transfer"])  # the older fee can still apply
        self.assertEqual(trust.risky_extensions(fee(0, 0)), [])
        self.assertEqual(len(trust.risky_extensions(fee(0, 0, D))), 1)  # fee can be raised later
        self.assertEqual(trust.risky_extensions({"extensions": [{"extension": "transferFeeConfig", "state": {}}]}), ["transfer fee could not be read"])
        self.assertEqual(len(trust.risky_extensions({"extensions": [{"extension": "transferHook", "state": {"authority": D, "programId": None}}]})), 1)
        self.assertEqual(len(trust.risky_extensions({"extensions": [{"extension": "pausableConfig", "state": {"authority": None, "paused": True}}]})), 1)
        self.assertEqual(len(trust.risky_extensions({"extensions": [{"extension": "nonTransferable"}]})), 1)

    def test_verdict_risky(self):
        self.assertEqual(verdict.solana({"flags": [{"code": "S_ext"}]})[0], "Risky")


if __name__ == "__main__":
    unittest.main()
