from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

from scripts.test_vm_nightly.self_profile import check


class ProfileCase(IsolatedAsyncioTestCase):
    async def test_subject_binding(self):
        member, unbound = AsyncMock(), AsyncMock()
        profile = Mock(status_code=200, headers={"cache-control": "no-store"})
        row = dict(id="local", tenant_id="one", is_active=True, deleted_at=None)
        profile.json.return_value = row
        member.get.side_effect = [profile, Mock(status_code=403)]
        unbound.get.return_value.status_code = 404
        args = dict(tenant="one", other_tenant="two", user="local")
        await check(member, unbound, **args)
        member.get.assert_awaited_with("/api/v1/me/profile", headers={"X-Tenant-ID": "two"}, follow_redirects=False)
        for change in (dict(id="other"), dict(tenant_id="two"), dict(password="private"), dict(is_active=False)):
            member.get.side_effect = [profile]
            profile.json.return_value = dict(row, **change)
            with self.assertRaises(AssertionError):
                await check(member, unbound, **args)
