import unittest
from unittest.mock import AsyncMock, patch

from scripts.test_vm_nightly.group_registry import check
from scripts.test_vm_nightly.suites import run_suite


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

    def test_fixed_guest_operation(self):
        with patch("scripts.test_vm_nightly.suites.remote_probe") as probe:
            probe.return_value = "storage-group-miss-confirmed\n"
            self.assertEqual(run_suite("storage-group-registry", {}, None), "missing-allocation")
            probe.assert_called_once_with({}, "storage-group-registry")
            probe.return_value = "ok\n"
            with self.assertRaises(ValueError):
                run_suite("storage-group-registry", {}, None)
