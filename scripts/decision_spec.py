"""Executable HM-046 scenario for an isolated CI stack with synthetic tenants."""
from uuid import uuid4


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def scenario(post, accounting, tenant, caller, name, expected, mode="platform", task=None):
    request_id = str(uuid4())
    subject = {"tenant_id": tenant}
    if task:
        subject["task_id"] = task
    inputs = {
        "prompt_class": "chat",
        "current_model": "fixture-model",
        "candidates": [{"model_id": "fixture-model", "tier": "standard",
                        "locality": "remote", "provider": "fixture"}],
    }
    suggestion = {"model_id": "fixture-model"}
    if caller == "pricing":
        inputs = {"pool_id": "synthetic@default", "current_cents": 500, "utilization_bps": 5000}
        suggestion = {"direction": "hold"}
    body = {"request_id": request_id, "decision_class": name, "subject": subject, "input": inputs}
    for other in ("aiuditor", "pricing", "conductor"):
        if other != caller:
            code, _ = post(other, tenant, body)
            require(code == 403, "unassigned caller accepted")
    code, response = post(caller, tenant, body)
    require(code == 200 and response["status"] == expected, "unexpected policy outcome")
    if expected == "suggested":
        require(response["result"] == suggestion, "invalid suggestion")
    else:
        require("result" not in response, "non-decision returned advice")
    code, replay = post(caller, tenant, body)
    require(code == 200 and replay["replayed"] and replay["status"] == expected, "missing replay")
    require("result" not in replay, "replay disclosed a result")
    rows = accounting(tenant, caller, name, request_id)
    attempts = int(expected != "deny" and name != "decision.model_selection")
    require(len(rows["attempts"]) == attempts, "incorrect attempt count")
    require(len(rows["usage"]) == 1, "incorrect summary count")
    flags = (mode == "platform", mode == "hourly", mode == "customer_key")
    for row in rows["attempts"] + rows["usage"]:
        require((row["platform_only"], row["hourly_internal"], row["customer_key"]) == flags,
                "unexpected metering flags")
    require(len(rows["customer_usage"]) == int(mode == "token"), "incorrect customer charge count")


def qualify(post, accounting, tenant, denied_tenant, tasks):
    """Use synthetic service identities and read isolated Plane accounting rows."""
    for name, caller in [("decision.model_review", "conductor"), ("decision.model_selection", "conductor"),
                         ("decision.pricing_advice", "pricing")]:
        scenario(post, accounting, tenant, caller, name, "suggested")
        scenario(post, accounting, denied_tenant, caller, name, "deny")
    for mode in ("token", "hourly", "customer_key"):
        scenario(post, accounting, tenant, "conductor", "decision.model_review", "suggested", mode, tasks[mode])
    scenario(post, accounting, tenant, "conductor", "decision.model_review", "refused", "platform", tasks["refused"])
