from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from scripts.test_vm_nightly.operator_audit import check


class OperatorAuditCase(IsolatedAsyncioTestCase):
    async def test_pages_and_scope(self):
        tenant, newest, previous = [str(uuid4()) for _ in range(3)]

        def reply(offset, entry, scope):
            result = Mock(status_code=200)
            result.json.return_value = dict(limit=1, offset=offset, items=[dict(id=entry, tenant_id=scope)])
            return result

        async def run(scope):
            client = AsyncMock()
            client.get.side_effect = [reply(0, newest, tenant), reply(1, previous, scope)]
            await check(client, tenant=tenant, newest=newest, previous=previous)

        await run(tenant)
        with self.assertRaises(AssertionError):
            await run(str(uuid4()))
