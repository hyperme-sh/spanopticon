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

    async def test_changes_require_fresh_ids_and_cleanup(self):
        from uuid import uuid4
        from scripts.test_vm_nightly.group_membership import check_changes

        def reply(member):
            return SimpleNamespace(status_code=200, headers={"cache-control": "no-store"},
                                   json=lambda: {"member": member})

        def grant():
            key = str(uuid4())
            return SimpleNamespace(status_code=201, json=lambda: {"id": key})

        fixture = dict(tenant=str(uuid4()), user=str(uuid4()), group=str(uuid4()), subject="member")
        for reuse in (False, True):
            first = grant()
            admin = SimpleNamespace(post=AsyncMock(side_effect=[first, first if reuse else grant()]),
                                    delete=AsyncMock(return_value=SimpleNamespace(status_code=204)))
            acl = SimpleNamespace(post=AsyncMock(side_effect=[
                reply(False), reply(True), reply(False), reply(True), reply(False)
            ]))
            if reuse:
                with self.assertRaisesRegex(AssertionError, "reused"):
                    await check_changes(admin, acl, **fixture)
            else:
                await check_changes(admin, acl, **fixture)
                self.assertEqual(acl.post.await_count, 5)
            self.assertEqual(admin.delete.await_count, 2)
