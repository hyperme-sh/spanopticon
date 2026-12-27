from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from scripts.test_vm_nightly.group_membership import check


class MembershipCase(IsolatedAsyncioTestCase):
    async def test_private_user_decisions(self):
        def reply(value, status=200):
            return SimpleNamespace(status_code=status, headers={"cache-control": "no-store"},
                                   json=lambda: {"member": value})

        fixture = dict(tenant="one", other_tenant="two", group="group", subject="member", nonmember="other")
        client = SimpleNamespace(post=AsyncMock(side_effect=[
            reply(True), reply(False), reply(False), reply(None, 403)
        ]))
        await check(client, **fixture)
        calls = client.post.await_args_list
        self.assertEqual([c.kwargs["json"]["subject"] for c in calls], ["member", "other", "member", "member"])
        self.assertEqual([c.kwargs["json"]["tenant_id"] for c in calls], ["one", "one", "two", "one"])
        self.assertEqual(calls[-1].kwargs["headers"]["X-Tenant-ID"], "two")
        for bad in (reply(1), reply(True, 503)):
            client.post = AsyncMock(return_value=bad)
            with self.assertRaises(AssertionError):
                await check(client, **fixture)
