import asyncio
from dataclasses import replace
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from examples.settlement.adapter import Adapter, TestProcessor, test_verifier
from examples.settlement.contract import SettlementIntent, SignedSettlementIntent


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.processor = TestProcessor()
        self.adapter = Adapter(self.processor, test_verifier({("signer", "wallet"): self.key.public_key()}))
        self.intent = SettlementIntent("wallet", 100, "TEST", "local", "one")

    def signed(self, intent=None):
        intent = intent or self.intent
        return SignedSettlementIntent(intent, "signer", self.key.sign(intent.signing_bytes()))

    async def test_concurrent_replay_has_one_operation(self):
        results = await asyncio.gather(*(self.adapter.settle(self.signed()) for _ in range(10)))
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(results[0].status, "accepted")
        self.assertEqual(len(self.processor.operations), 1)

    async def test_conflicting_replay_refused(self):
        await self.adapter.settle(self.signed())
        with self.assertRaises(ValueError):
            await self.adapter.settle(self.signed(replace(self.intent, amount=101)))
        self.assertEqual(len(self.processor.operations), 1)

    async def test_invalid_signature_and_wrong_wallet_have_no_effect(self):
        forged = Ed25519PrivateKey.generate().sign(self.intent.signing_bytes())
        for signed in (replace(self.signed(), signature=forged),
                       self.signed(replace(self.intent, wallet="other")),
                       replace(self.signed(), signer="other")):
            with self.assertRaises(PermissionError):
                await self.adapter.settle(signed)
        self.assertFalse(self.processor.operations)
