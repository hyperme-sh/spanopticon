"""TEST-VM nightly env guard contract."""
import unittest

from scripts.test_vm_nightly.env_guard import missing_required, refuse_unprovisioned


class TestVmEnvGuardTests(unittest.TestCase):
    def test_missing_env_lists_names(self):
        missing = missing_required({})
        self.assertIn("STACKS_TEST_SSH_TARGET", missing)
        self.assertIn("TEST_SSH_KEY", missing)

    def test_refuse_unprovisioned_message(self):
        with self.assertRaisesRegex(ValueError, "vm-test-plane-spano-eus2"):
            refuse_unprovisioned({})