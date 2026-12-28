from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from scripts.test_vm_nightly.operator_user_search import check


class DirectoryCase(IsolatedAsyncioTestCase):
    async def test_ban_scope(self):
        tenant, user, ban = [str(uuid4()) for _ in range(3)]
        email = "member@example.org"

        async def run(subject):
            client = AsyncMock()
            first, last = Mock(status_code=200), Mock(status_code=200)
            active = dict(id=ban, tenant_id=tenant, subject_kind="user", subject_id=subject,
                          active=True, lifted_at=None)
            row = dict(id=user, tenant_id=tenant, email=email, active_ban=active)
            first.json.return_value = dict(items=[row], total=1, limit=1, offset=0)
            last.json.return_value = dict(items=[], total=1, limit=1, offset=1)
            client.get.side_effect = [first, last]
            await check(client, tenant=tenant, user=user, email=email, ban=ban)

        await run(user)
        with self.assertRaises(AssertionError):
            await run(str(uuid4()))

    async def test_organization_scope(self):
        from scripts.test_vm_nightly.operator_user_search import check_organization

        client = AsyncMock()
        tenant, org = str(uuid4()), str(uuid4())
        reply = Mock(status_code=200)
        client.get.return_value = reply
        row = dict(id=org, tenant_id=tenant, legal_name="North Lab")
        reply.json.return_value = dict(items=[row])
        await check_organization(client, tenant=tenant, organization=org, legal_name="North Lab")
        row["tenant_id"] = str(uuid4())
        with self.assertRaises(AssertionError):
            await check_organization(client, tenant=tenant, organization=org, legal_name="North Lab")
