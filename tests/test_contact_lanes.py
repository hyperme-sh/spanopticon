import asyncio
from base64 import b64encode
from hashlib import sha256
from types import SimpleNamespace
import unittest

from scripts.test_vm_nightly.contact_lanes import check


class Fixture:
    def __init__(self):
        self.active = self.peak = 0
        self.messages = {}

    async def get(self, path):
        rows = list(self.messages.get(path, {}).values())
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"messages": rows})

    async def post(self, path, *, content, headers):
        self.active += 1
        self.peak = max(self.active, self.peak)
        await asyncio.sleep(0)
        self.active -= 1
        if self.active >= 8:
            return SimpleNamespace(status_code=429, json=lambda: {"detail": "Edge busy"})
        rows = self.messages.setdefault(path, {})
        key = sha256(content).hexdigest()
        rate = 10 if "first-contact" in path else 30
        if key not in rows and len(rows) >= rate:
            return SimpleNamespace(status_code=429, json=lambda: {"detail": "Lane storage limit reached"})
        rows[key] = dict(id=key, ciphertext=b64encode(content).decode("ascii"))
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"id": key})


class LaneContract(unittest.IsolatedAsyncioTestCase):
    async def test_concurrency_and_capacity(self):
        client = Fixture()
        await check(client)
        self.assertGreater(client.peak, 1)
        self.assertLess(client.peak, 8)

    async def test_edge_refusal_is_not_quota(self):
        client = Fixture()
        client.active = 8
        with self.assertRaisesRegex(RuntimeError, "edge throttling"):
            await check(client)
