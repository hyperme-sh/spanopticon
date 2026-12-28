from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4

from scripts.test_vm_nightly.group_creation import check


class GroupCreationCase(IsolatedAsyncioTestCase):
    async def test_checks_created_scope_and_preserves_first_write(self):
        tenant, role = str(uuid4()), str(uuid4())
        group = {}

        def post(path, *, headers, json, follow_redirects):
            self.assertEqual(path, "/api/v1/groups")
            self.assertEqual(headers["X-Tenant-ID"], tenant)
            if group:
                self.assertEqual(json["name"], group["name"])
                return SimpleNamespace(status_code=409)
            group.update(json, tenant_id=tenant, id=str(uuid4()))
            return SimpleNamespace(status_code=201, json=group.copy)

        client = SimpleNamespace(post=AsyncMock(side_effect=post), get=AsyncMock())
        client.get.return_value = SimpleNamespace(status_code=200, json=group.copy)
        await check(client, tenant=tenant, role=role)
        self.assertEqual(client.get.await_args.args[0], "/api/v1/groups/" + group["id"])
        group.clear()
        client.get.return_value = SimpleNamespace(status_code=200, json=lambda: dict(group, description="changed"))
        with self.assertRaisesRegex(AssertionError, "changed"):
            await check(client, tenant=tenant, role=role)
