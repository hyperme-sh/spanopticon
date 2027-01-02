"""Exercise disposable service grants inside the isolated Compose CI network."""
import json
from datetime import UTC, datetime
from http.client import HTTPConnection
from uuid import UUID, uuid4


def scenarios(fixture):
    tenant = str(UUID(fixture["tenant"]))
    now = datetime.now(UTC).isoformat()
    probe = dict(timestamp=now, latencyMs=1, httpStatus=200, ok=True,
                 status="operational", errorCategory="none")
    batch = {"probes": {name: probe for name in
                        ("fyberlabs", "hypermesh", "brewnix", "s3rch", "gitlab", "erp")}}
    base = "/api/v1/hypermesh"
    yield "plane.gateway.index", "plane", base + "/internal/renter-key-index", None, None, "keys"
    yield ("acl.squad.lookup", "acl", f"/internal/plane/{fixture['scope']}/snapshot",
           tenant, {"forum": fixture["forum"], "delegationId": fixture["delegationId"]}, "snapshot")
    yield ("plane.marketplace.listings", "plane", f"{base}/internal/marketplace/{tenant}/listings",
           tenant, None, "items")
    yield "spanopticon.status.write", "plane", base + "/status/probes", tenant, batch, "accepted"
    yield "spanopticon.status.read", "plane", base + "/status/probes", tenant, None, "history"


def exchange(host, path, headers, body):
    # Keep responses and credentials out of CI output. Never follow redirects.
    conn = HTTPConnection(host, 8000, timeout=10)
    try:
        conn.request("GET" if body is None else "POST", path,
                     None if body is None else json.dumps(body), headers)
        response = conn.getresponse()
        return response.status, json.load(response) if response.status == 200 else None
    finally:
        conn.close()


def exercise(fixture, send=exchange):
    for scope, host, path, tenant, body, field in scenarios(fixture):
        tokens = fixture["tokens"][scope]
        headers = {"Content-Type": "application/json"}
        if tenant:
            headers["X-Tenant-ID"] = tenant
        for case in ("valid", "wrongIssuer", "wrongAudience", "wrongScope", "wrongClient",
                     "expired", "user", "retired", "wrongTenant"):
            if case == "wrongTenant" and not tenant:
                continue
            if case == "retired":
                key = {"keys": "X-Internal-Token", "items": "Authorization"}.get(field, "X-Api-Key")
                auth = {key: "Bearer retired" if key == "Authorization" else "retired"}
            else:
                token = tokens["valid" if case == "wrongTenant" else case]
                if not token:
                    raise ValueError(f"Missing {scope} {case} fixture")
                auth = {"Authorization": "Bearer " + token}
            if case == "wrongTenant":
                auth["X-Tenant-ID"] = str(uuid4())
            status, data = send(host, path, headers | auth, body)
            if case == "valid":
                if status != 200 or field not in data or (field == "accepted" and data[field] is not True):
                    raise AssertionError(f"{scope} valid grant returned {status} or invalid payload")
            elif status not in (401, 403):
                raise AssertionError(f"{scope} {case} returned {status}")


if __name__ == "__main__":
    import sys
    exercise(json.load(sys.stdin))
