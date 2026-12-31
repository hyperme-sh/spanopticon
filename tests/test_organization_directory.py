from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4

from scripts.test_vm_nightly.organization_directory import check


class OrganizationDirectoryCase(IsolatedAsyncioTestCase):
    async def test_detail_and_filtered_pages(self):
        tenant, organization = str(uuid4()), str(uuid4())
        fields = dict(tenant=tenant, organization=organization, legal_name="Acme")
        row = dict(id=organization, tenant_id=tenant, legal_name="Acme")

        def reply(**data):
            return SimpleNamespace(status_code=200, json=lambda: data)

        def client(item):
            return SimpleNamespace(get=AsyncMock(side_effect=[
                reply(**row), reply(total=1, limit=1, offset=0, items=[item]),
                reply(total=1, limit=1, offset=1, items=[])]))

        good = client(row)
        await check(good, **fields)
        self.assertEqual(good.get.await_args.kwargs["params"], dict(q="aCME", limit=1, offset=1))
        with self.assertRaisesRegex(AssertionError, "page mismatch"):
            await check(client(dict(row, tenant_id=str(uuid4()))), **fields)
