from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

from scripts.test_vm_nightly.membership_consistency import check


def response(**data):
    value = Mock(status_code=200)
    value.json.return_value = data
    return value


class MembershipCase(IsolatedAsyncioTestCase):
    async def test_revocation_must_reach_both_reads(self):
        for stale in ("none", "grant", "page"):
            admin, member = AsyncMock(), AsyncMock()
            admin.put.return_value.status_code = 200
            admin.delete.return_value.status_code = 204
            empty = response(total=0, items=[])
            full = response(total=1, items=[dict(tenant_id="one", id="lab")])
            member.get.side_effect = [empty, full, full if stale == "page" else empty]
            member.post.side_effect = [response(allowed=flag) for flag in (False, True, stale == "grant")]
            run = check(admin, member, tenant="one", organization="lab", user="person")
            if stale == "none":
                await run
            else:
                with self.assertRaises(AssertionError):
                    await run
            admin.delete.assert_awaited_once()
