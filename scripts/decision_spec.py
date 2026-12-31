"""Executable HM-046 scenario for an isolated CI stack with synthetic tenants."""
from uuid import uuid4


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def qualify(post, accounting, tenant, denied_tenant):
    """post uses the named fixture identity. accounting reads isolated Plane rows."""
    for subject, expected in [(tenant, "suggested"), (denied_tenant, "deny")]:
        request_id = str(uuid4())
        body = {
            "request_id": request_id,
            "decision_class": "decision.model_review",
            "subject": {"tenant_id": subject},
            "input": {
                "prompt_class": "chat",
                "current_model": "fixture-model",
                "candidates": [{"model_id": "fixture-model", "tier": "standard",
                                "locality": "remote", "provider": "fixture"}],
            },
        }
        for other in ("aiuditor", "pricing"):
            code, _ = post(other, subject, body)
            require(code == 403, "unassigned caller accepted")
        code, response = post("conductor", subject, body)
        require(code == 200 and response["status"] == expected, "unexpected policy outcome")
        if expected == "suggested":
            require(response["result"] == {"model_id": "fixture-model"}, "invalid route")
        else:
            require("result" not in response, "denial returned advice")
        code, replay = post("conductor", subject, body)
        require(code == 200 and replay["replayed"] and replay["status"] == expected, "missing replay")
        require("result" not in replay, "replay disclosed a result")
        rows = accounting(subject, "conductor", body["decision_class"], request_id)
        require(len(rows["attempts"]) == int(expected == "suggested"), "incorrect attempt count")
        require(len(rows["usage"]) == 1 and rows["usage"][0]["platform_only"], "background billing")
        require(not rows["customer_usage"], "unexpected customer charge")
