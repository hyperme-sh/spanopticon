"""Keycloak bootstrap verify contract (no live Keycloak in unit tests)."""
import unittest

from scripts.keycloak import realm_bootstrap, verify_realm


class VerifyRealmTests(unittest.TestCase):
    def test_required_contract_targets(self):
        self.assertIn("controlplane-frontend", verify_realm.REQUIRED_CLIENTS)
        self.assertEqual(set(verify_realm.REQUIRED_BROKERS), {"microsoft", "github", "google"})

    def test_live_reconcile_falls_back_when_target_admin_empty(self):
        env = {
            "KC_TEST_KEYCLOAK_URL": "https://auth.test.hyperme.sh",
            "KC_TEST_BOOTSTRAP_ADMIN_USERNAME": "",
            "KC_TEST_BOOTSTRAP_ADMIN_PASSWORD": " ",
            "KC_BOOTSTRAP_ADMIN_USERNAME": "bootstrap-user",
            "KC_BOOTSTRAP_ADMIN_PASSWORD": "bootstrap-secret",
        }
        admin = realm_bootstrap.live_reconcile_admin_env("test", env)
        self.assertEqual(admin["KEYCLOAK_INTERNAL_URL"], "https://auth.test.hyperme.sh")
        self.assertEqual(admin["KC_BOOTSTRAP_ADMIN_USERNAME"], "bootstrap-user")
        self.assertEqual(admin["KC_BOOTSTRAP_ADMIN_PASSWORD"], "bootstrap-secret")