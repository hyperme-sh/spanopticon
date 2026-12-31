import unittest
from uuid import uuid4

from scripts.decision_spec import qualify


class DecisionSpecTests(unittest.TestCase):
    def test_decision_contract(self):
        tenant, denied = str(uuid4()), str(uuid4())
        tasks = {key: str(uuid4()) for key in ("token", "hourly", "customer_key", "refused")}
        seen = {}

        def post(identity, subject, body):
            pricing = body["decision_class"] == "decision.pricing_advice"
            if identity != ("pricing" if pricing else "conductor"):
                return 403, {}
            key = body["request_id"]
            task = body["subject"].get("task_id")
            status = "deny" if subject == denied else "suggested"
            if task == tasks["refused"]:
                status = "refused"
            result = {"status": status, "replayed": key in seen}
            if key not in seen and status == "suggested":
                result["result"] = {"direction": "hold"} if pricing else {"model_id": "fixture-model"}
            seen[key] = task
            return 200, result

        def accounting(subject, caller, decision, key):
            task = seen[key]
            flags = {"platform_only": task in (None, tasks["refused"]),
                     "hourly_internal": task == tasks["hourly"], "customer_key": task == tasks["customer_key"]}
            attempted = subject != denied and decision != "decision.model_selection"
            return {"attempts": [flags] if attempted else [], "usage": [flags],
                    "customer_usage": [{}] if task == tasks["token"] else []}

        qualify(post, accounting, tenant, denied, tasks)
        self.assertEqual(len(seen), 10)
        with self.assertRaisesRegex(AssertionError, "incorrect attempt count"):
            qualify(post, lambda *args: {"attempts": [{}, {}]}, tenant, denied, tasks)
