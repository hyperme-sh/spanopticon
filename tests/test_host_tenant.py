from functools import partial
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from scripts.test_vm_nightly.host_tenant import check


class HostTenantCase(IsolatedAsyncioTestCase):
    async def test_active_and_disabled(self):
        active, inactive = uuid4(), uuid4()
        client = AsyncMock()

        def reply(override, path, *, json, headers, follow_redirects):
            self.assertEqual(path, "/api/v1/internal/host-authority")
            self.assertFalse(follow_redirects)
            self.assertEqual(headers["X-Tenant-ID"], json["tenant_id"])
            result = Mock(status_code=200, headers={"cache-control": "no-store"})
            data = dict(json, active=json["tenant_id"] == str(active))
            result.json.return_value = {**data, **override}
            return result

        client.post.side_effect = partial(reply, {})
        await check(client, active_tenant=active, inactive_tenant=inactive)
        self.assertEqual(client.post.await_count, 2)
        for override in ({"active": 1}, {"active": True}, {"request_id": "stale"}, {"tenant_id": "foreign"}):
            client.post.side_effect = partial(reply, override)
            with self.assertRaises(AssertionError):
                await check(client, active_tenant=active, inactive_tenant=inactive)
