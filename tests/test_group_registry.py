import unittest
from unittest.mock import AsyncMock, patch

from scripts.test_vm_nightly.group_registry import check
from scripts.test_vm_nightly.ssh_compose import check_group_registry


class GroupProbe(unittest.IsolatedAsyncioTestCase):
    async def test_only_missing_allocation_qualifies(self):
        store = AsyncMock()
        store.call.side_effect = KeyError
        await check(store, KeyError, "fresh")
        store.call.assert_awaited_once_with("observe", "fresh", location="0" * 64)
        store.call.side_effect = PermissionError
        with self.assertRaises(PermissionError):
            await check(store, KeyError, "fresh")
        store.call.side_effect = None
        with self.assertRaises(RuntimeError):
            await check(store, KeyError, "fresh")

    def test_runs_inside_storage(self):
        with patch("scripts.test_vm_nightly.ssh_compose._remote") as run:
            check_group_registry({})
            self.assertIn("exec -T storage /opt/storage/bin/python -I -", run.call_args.args[1])
            self.assertIn("GroupRegistry", run.call_args.kwargs["source"])
