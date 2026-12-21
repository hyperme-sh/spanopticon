"""Keycloak bootstrap verify contract (no live Keycloak in unit tests)."""
import unittest

from scripts.keycloak import verify_realm


class VerifyRealmTests(unittest.TestCase):
    def test_required_contract_targets(self):
        self.assertIn("controlplane-frontend", verify_realm.REQUIRED_CLIENTS)
        self.assertEqual(set(verify_realm.REQUIRED_BROKERS), {"microsoft", "github", "google"})