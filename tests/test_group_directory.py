from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4

from scripts.test_vm_nightly.group_directory import check


class DirectoryCase(IsolatedAsyncioTestCase):
    async def test_checks_reverse_membership_and_empty_page(self):
        tenant, group, first, second = [str(uuid4()) for _ in range(4)]
        fixture = dict(tenant=tenant, group=group, users=[first, second])

        def response(**body):
            return SimpleNamespace(status_code=200, json=lambda: body)

        def client(scope, *, missing=False):
            pages = [response(total=2, limit=1, offset=index, items=items)
                     for index, items in enumerate([[dict(user_id=first, group_id=group)],
                                                    [dict(user_id=second, group_id=group)], []])]
            detail = dict(id=group, tenant_id=scope, name="Team")
            reverse = response(total=1, items=[detail])
            results = [response(total=1, limit=1, offset=0, items=[] if missing else [detail]),
                       response(total=1, limit=1, offset=1, items=[])]
            return SimpleNamespace(get=AsyncMock(side_effect=[
                *pages, reverse, reverse, response(**detail), *results]))

        valid = client(tenant)
        await check(valid, **fixture)
        self.assertEqual(valid.get.await_count, 8)
        self.assertEqual(valid.get.await_args_list[2].kwargs["params"], {"limit": 1, "offset": 2})
        with self.assertRaisesRegex(AssertionError, "assignment"):
            await check(client(str(uuid4())), **fixture)
        self.assertEqual(valid.get.await_args_list[6].kwargs["params"], {"q": "tEAM", "limit": 1, "offset": 0})
        with self.assertRaisesRegex(AssertionError, "search"):
            await check(client(tenant, missing=True), **fixture)
