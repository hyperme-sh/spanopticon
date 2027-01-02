import unittest
from uuid import uuid4

from scripts.service_grants import exercise, scenarios


class ServiceGrants(unittest.TestCase):
    def test_matrix_and_denial(self):
        fixture = dict(tenant=str(uuid4()), scope="journal", forum="forum", delegationId="a"*64)
        cases = list(scenarios(fixture))
        fixture["tokens"] = {scope: {case: case for case in (
            "valid", "wrongIssuer", "wrongAudience", "wrongScope", "wrongClient", "expired", "user"
        )} for scope, *_ in cases}
        calls = []

        def send(host, path, headers, body):
            calls.append((host, path))
            if (headers.get("Authorization") != "Bearer valid"
                    or headers.get("X-Tenant-ID", fixture["tenant"]) != fixture["tenant"]):
                return 403, None
            return 200, {field: True for *_, field in cases}

        exercise(fixture, send)
        self.assertEqual(len(calls), 44)
        self.assertEqual(len(fixture["tokens"]), 5)
        with self.assertRaisesRegex(AssertionError, "wrongIssuer"):
            exercise(fixture, lambda *_: (200, {"keys": []}))
