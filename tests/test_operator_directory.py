from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4

from scripts.test_vm_nightly.operator_directory import check


class OperatorDirectoryCase(IsolatedAsyncioTestCase):
    async def test_roster_and_cleanup(self):
        tenant, user, group, role, original = [str(uuid4()) for _ in range(5)]
        fixture = dict(tenant=tenant, user=user, group=group, group_name="team", role=role, original_role=original)

        def reply(**data):
            return SimpleNamespace(status_code=200, json=lambda: data)

        def roster(current):
            return reply(total=1, items=[dict(user_id=user, group_id=group, role_id=current)])

        def client(observed):
            empty = reply(total=0, items=[])
            add = reply(user_id=user, group="team", op="add")
            return SimpleNamespace(
                get=AsyncMock(side_effect=[empty, roster(original), roster(observed), empty]),
                post=AsyncMock(side_effect=[add, add, reply(user_id=user, role_id=role),
                                           reply(user_id=user, role_id=original),
                                           reply(user_id=user, group="team", op="remove")]))

        await check(client(role), **fixture)
        stale = client(original)
        with self.assertRaisesRegex(AssertionError, "roster"):
            await check(stale, **fixture)
        self.assertEqual(stale.post.await_args_list[-2].kwargs["json"]["role_id"], original)
        self.assertEqual(stale.post.await_args.kwargs["json"]["op"], "remove")
