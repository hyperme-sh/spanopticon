from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

from scripts.test_vm_nightly.tenant_contexts import check


class TenantContextsCase(IsolatedAsyncioTestCase):
    async def test_exact_contexts(self):
        member, unbound = AsyncMock(), AsyncMock()
        expected = [dict(id="one", name="Tenant", network_id="network", network_admin=False)]
        for client, tenants in ((member, expected), (unbound, [])):
            reply = Mock(status_code=200, headers={"cache-control": "no-store"})
            reply.json.return_value = dict(tenants=tenants)
            client.get.return_value = reply
        await check(member, unbound, expected=expected)
        unbound.get.return_value.json.return_value = dict(tenants=expected)
        with self.assertRaises(AssertionError):
            await check(member, unbound, expected=expected)
