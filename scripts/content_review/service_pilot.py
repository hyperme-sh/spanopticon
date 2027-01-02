"""Exercise review grants through disposable CI callers without recording credentials."""
from uuid import UUID, uuid4


def exercise(principal, model, issue, send):
    """issue(replica, case) supplies a disposable grant. send returns (status, JSON)."""
    tenant = str(UUID(principal["tenant_id"]))
    plane = f"/api/v1/hypermesh/internal/ai/{tenant}/model-rates"
    status = "/internal/verification/platform-status"
    observed = []
    for replica in ("ai-service-1", "ai-service-2", "aiuditor"):
        ai = replica != "aiuditor"
        path = plane if ai else status
        body = {"models": [model]} if ai else principal
        for case in ("valid", "wrongIssuer", "wrongAudience", "wrongScope", "wrongClient",
                     "expired", "user", "retired", "wrongTenant" if ai else "admin"):
            headers = {"X-Tenant-ID": tenant} if ai else {}
            if case == "wrongTenant":
                headers["X-Tenant-ID"] = str(uuid4())
            token = issue(replica, "valid" if case in {"wrongTenant", "admin"} else case)
            if not token:
                raise AssertionError(f"{replica} missing {case} fixture")
            if not ai and case == "retired":
                headers["X-Verification-Platform-Status-Token"] = token
            else:
                headers["Authorization"] = "Bearer " + token
            if case == "admin":
                route = "/internal/verification/platform-permissions/revoke"
                payload = dict(body, permission="security_research")
            else:
                route, payload = path, body
            code, data = send(replica, route, headers, payload)
            if case == "valid":
                ok = code == 200 and isinstance(data, dict) and (
                    isinstance(data.get(model), dict) if ai else
                    data.get("tenant_id") == tenant and data.get("member_id") == principal["member_id"]
                    and type(data.get("identity_verified")) is bool)
            else:
                ok = code in (401, 403)
            if not ok:
                raise AssertionError(f"{replica} {case} failed with HTTP {code}")
            observed.append((replica, case))
    return observed
