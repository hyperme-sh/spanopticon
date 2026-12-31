from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from scripts.test_vm_nightly.tenant_role import check


class TenantRoleCase(IsolatedAsyncioTestCase):
    async def test_disposable_member(self):
        tenant, user, role, foreign = [str(uuid4()) for _ in range(4)]
        admin, member = AsyncMock(), AsyncMock()
        member.patch.return_value.status_code = 403
        args = dict(tenant=tenant, user=user, role=role, foreign_role=foreign)

        def reply(status, current=None):
            result = Mock(status_code=status)
            result.json.return_value = dict(id=user, tenant_id=tenant, role_id=current)
            return result

        admin.patch.side_effect = [reply(404), reply(202, role), reply(409), reply(409), reply(202), reply(409)]
        await check(admin, member, **args)
        self.assertEqual(admin.patch.await_count, 6)
        self.assertEqual(member.patch.await_count, 2)
        admin.patch.side_effect = [reply(404), reply(202, foreign)]
        with self.assertRaisesRegex(AssertionError, "Incorrect"):
            await check(admin, member, **args)
