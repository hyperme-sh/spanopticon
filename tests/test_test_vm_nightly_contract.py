"""TEST-VM nightly env guard contract."""
import unittest
from unittest import mock

from scripts.test_vm_nightly import suites
from scripts.test_vm_nightly.env_guard import missing_required, refuse_unprovisioned


class TestVmEnvGuardTests(unittest.TestCase):
    def test_missing_env_lists_names(self):
        missing = missing_required({})
        self.assertIn("STACKS_TEST_SSH_TARGET", missing)
        self.assertIn("TEST_SSH_KEY", missing)

    def test_refuse_unprovisioned_message(self):
        with self.assertRaisesRegex(ValueError, "vm-test-plane-spano-eus2"):
            refuse_unprovisioned({})

    def test_keycloak_health_ignores_trailing_slash_on_issuer(self):
        issuer = "https://auth.test.hyperme.sh/realms/controlplane"
        document = {"issuer": issuer + "/"}
        with mock.patch("scripts.test_vm_nightly.suites.https_json", return_value=document):
            suites.keycloak_health({"TEST_KEYCLOAK_ISSUER": issuer})