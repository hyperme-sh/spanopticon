import unittest
from uuid import uuid4

from scripts.content_review.service_pilot import exercise


class ReviewServicePilot(unittest.TestCase):
    def test_grants(self):
        actor = dict(tenant_id=str(uuid4()), member_id=str(uuid4()), subject="fixture")
        calls = []

        def send(replica, path, headers, body):
            calls.append((replica, path))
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
            return 200, {"review": {"input_per_million": "1"}}

        def issue(replica, case):
            return case

        self.assertEqual(len(exercise(actor, "review", issue, send)), 27)
        self.assertEqual(len(calls), 27)
        for code in (200, 404, 503):
            def broken(*args):
                return (code, {}) if args[2].get("Authorization") != "Bearer valid" else send(*args)
            with self.assertRaisesRegex(AssertionError, "wrongIssuer"):
                exercise(actor, "review", issue, broken)
