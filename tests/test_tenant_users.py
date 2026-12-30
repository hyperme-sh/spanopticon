from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

from scripts.test_vm_nightly.tenant_users import check


class TenantUsersCase(IsolatedAsyncioTestCase):
    async def test_scoped_pages(self):
        admin, member = AsyncMock(), AsyncMock()
        member.get.return_value.status_code = 403
        rows = [dict(tenant_id="local", id=value) for value in ("a", "b")]

        def page(path, *, headers, params, follow_redirects):
            self.assertEqual(path, "/api/v1/users")
            self.assertFalse(follow_redirects)
            self.assertEqual(headers["X-Tenant-ID"], "local")
            self.assertEqual(params["q"], "team")
            start, size = params["offset"], params["limit"]
            response = Mock(status_code=200)
            response.json.return_value = dict(offset=start, limit=size, total=2, items=rows[start:start + size])
            return response

        admin.get.side_effect = page
        args = dict(tenant="local", search="team", expected=["a", "b"])
        await check(admin, member, **args)
        self.assertEqual(admin.get.await_count, 4)
        rows[1]["tenant_id"] = "foreign"
        with self.assertRaises(AssertionError):
            await check(admin, member, **args)
        member.get.return_value.status_code = 200
        with self.assertRaisesRegex(AssertionError, "Non-admin"):
            await check(admin, member, **args)
