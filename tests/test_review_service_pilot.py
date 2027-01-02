import unittest
from uuid import uuid4

from scripts.content_review.service_pilot import exercise, valid_rates


class ReviewServicePilot(unittest.TestCase):
    def test_grants(self):
        actor = dict(tenant_id=str(uuid4()), member_id=str(uuid4()), subject="fixture")
        calls = []
        missing = []

        def send(replica, path, headers, body):
            calls.append((replica, path))
            if "Authorization" not in headers and "X-Verification-Platform-Status-Token" not in headers:
                missing.append((replica, path.split("/")[-1]))
                return 401, None
            if headers.get("Authorization") != "Bearer valid":
                return 401, None
            if path.endswith("/revoke"):
                return 403, None
            if replica == "aiuditor":
                self.assertEqual(body, actor)
                return 200, dict(actor, identity_verified=False)
            if headers["X-Tenant-ID"] != actor["tenant_id"]:
                return 403, None
            self.assertEqual(body, {"models": ["review"]})
            return 200, {"models": {"review": dict(input_per_million="1", output_per_million="2", complete_flat_usd="0", via_default=False)}}

        def issue(replica, case):
            return case

        results = exercise(actor, "review", issue, send)
        self.assertEqual(len(results), 40)
        for replica in ("ai-service-1", "ai-service-2", "aiuditor"):
            for case in ("unknownKey", "invalidSignature", "sibling"):
                self.assertIn((replica, case), results)
        self.assertEqual(len(calls), 40)
        self.assertCountEqual(missing, [
            ("ai-service-1", "model-rates"), ("ai-service-2", "model-rates"),
            ("aiuditor", "platform-status"), ("aiuditor", "revoke"),
        ])
        for code in (200, 404, 503):
            def broken(*args):
                return (code, {}) if args[2].get("Authorization") != "Bearer valid" else send(*args)
            with self.assertRaisesRegex(AssertionError, "wrongIssuer"):
                exercise(actor, "review", issue, broken)

    def test_rate_contract(self):
        rates = dict(input_per_million="1", output_per_million="2", complete_flat_usd="0", via_default=False)
        self.assertFalse(valid_rates({}))
        for value in (None, "NaN", "-1", "Infinity", "missing", 0):
            self.assertFalse(valid_rates(dict(rates, output_per_million=value)))
