"""Bounded HTTPS helper contract."""
import unittest

from scripts.http_guard import keycloak_admin_base


class HttpGuardTests(unittest.TestCase):
    def test_accepts_hyperme_and_loopback_bases(self):
        self.assertEqual(
            keycloak_admin_base("https://auth.test.hyperme.sh"),
            "https://auth.test.hyperme.sh",
        )
        self.assertEqual(
            keycloak_admin_base("http://127.0.0.1:8080"),
            "http://127.0.0.1:8080",
        )

    def test_refuses_query_or_fragment(self):
        with self.assertRaises(ValueError):
            keycloak_admin_base("https://auth.test.hyperme.sh/realms/x?x=1")