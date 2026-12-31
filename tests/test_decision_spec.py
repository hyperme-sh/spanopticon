import unittest
from uuid import uuid4

from scripts.decision_spec import qualify


class DecisionSpecTests(unittest.TestCase):
    def test_background_and_denial(self):
        tenant, denied = str(uuid4()), str(uuid4())
        seen = set()

        def post(identity, subject, body):
            if identity != "conductor":
                return 403, {}
            key = body["request_id"]
            result = {"status": "deny" if subject == denied else "suggested", "replayed": key in seen}
            if key not in seen and subject == tenant:
                result["result"] = {"model_id": "fixture-model"}
            seen.add(key)
            return 200, result

        def accounting(subject, caller, decision, key):
            self.assertIn(key, seen)
            self.assertEqual((caller, decision), ("conductor", "decision.model_review"))
            return {"attempts": [] if subject == denied else [{}],
                    "usage": [{"platform_only": True}], "customer_usage": []}

        qualify(post, accounting, tenant, denied)
        self.assertEqual(len(seen), 2)
        with self.assertRaisesRegex(AssertionError, "incorrect attempt count"):
            qualify(post, lambda *args: {"attempts": [{}, {}]}, tenant, denied)
