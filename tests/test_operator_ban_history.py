from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from scripts.test_vm_nightly.operator_ban_history import check


class BanHistoryCase(IsolatedAsyncioTestCase):
    async def test_history_and_scope(self):
        tenant, device, lifted, active = [str(uuid4()) for _ in range(4)]

        async def run(scope):
            client = AsyncMock()
            history, empty = Mock(status_code=200), Mock(status_code=200)
            history.json.return_value = dict(items=[
                dict(id=value, subject_kind="device", tenant_id=scope, subject_id=device, active=value == active)
                for value in (lifted, active)
            ])
            empty.json.return_value = dict(items=[])
            client.get.side_effect = [history, empty]
            await check(client, tenant=tenant, device=device, lifted=lifted, active=active)

        await run(tenant)
        with self.assertRaises(AssertionError):
            await run(str(uuid4()))
