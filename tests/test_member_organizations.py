from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

from scripts.test_vm_nightly.member_organizations import check


class OrganizationCase(IsolatedAsyncioTestCase):
    async def test_member_pages(self):
        native, scoped = AsyncMock(), AsyncMock()
        org = dict(tenant_id="tenant", id="org", legal_name="Member organization")

        def page(offset, total=1):
            reply = Mock(status_code=200, headers={"cache-control": "no-store"})
            reply.json.return_value = dict(limit=1, offset=offset, total=total, items=[] if offset else [org])
            return reply

        for client in (native, scoped):
            client.get.side_effect = [page(0), page(1)]
        await check(native, scoped, tenant="tenant", organization=org)
        native.get.assert_awaited_with("/api/v1/authority/organizations",
                                       params=dict(tenant_id="tenant", limit=1, offset=1), follow_redirects=False)
        scoped.get.assert_awaited_with("/api/v1/organizations", headers={"X-Tenant-ID": "tenant"},
                                       params=dict(limit=1, offset=1), follow_redirects=False)
        native.get.side_effect = [page(0)]
        scoped.get.side_effect = [page(0, total=2)]
        with self.assertRaises(AssertionError):
            await check(native, scoped, tenant="tenant", organization=org)
