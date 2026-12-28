from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from scripts.test_vm_nightly.operator_peers import check


class PeerCase(IsolatedAsyncioTestCase):
    async def test_independent_readers(self):
        tenant, peer = str(uuid4()), str(uuid4())
        row = dict(id=peer, tenant_id=tenant, peer_tenant_id="external")

        def reader(rows):
            client = AsyncMock()
            response = Mock(status_code=200, headers={"cache-control": "no-store"})
            response.json.return_value = dict(items=rows)
            client.get.return_value = response
            return client

        args = dict(tenant=tenant, peer=peer, peer_tenant="external")
        await check(reader([row]), reader([row]), **args)
        for rows in ([], [row, row], [row, dict(row, tenant_id=str(uuid4()))]):
            with self.assertRaises(AssertionError):
                await check(reader([row]), reader(rows), **args)
