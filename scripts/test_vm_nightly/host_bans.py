"""Run inside staged User. The TEST registration fixture bans only the group."""
import http.client
import json
import os
from pathlib import Path
from uuid import uuid4


def check(post, tenant, group):
    for field, expected in (("groups", True), ("users", False), ("devices", False)):
        query = dict(version=1, request_id=str(uuid4()), operation="bans", tenant_id=str(tenant))
        reply = post({**query, field: [str(group)]})
        if (not isinstance(reply, dict) or reply.get("banned") is not expected
                or any(reply.get(key) != value for key, value in query.items())):
            raise ValueError("User ban predicate mismatch")


def post(query):
    key = Path(os.environ["HOST_IDENTITY_OWNER_TOKEN_FILE"]).read_text().strip()
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=8)
    try:
        connection.request("POST", "/api/v1/internal/host-authority", json.dumps(query), {
            "Authorization": "Bearer " + key, "X-Tenant-ID": query["tenant_id"],
            "Content-Type": "application/json",
        })
        response = connection.getresponse()
        if response.status != 200 or response.getheader("Cache-Control") != "no-store":
            raise ValueError("User ban check unavailable")
        data = response.read(2049)
        if len(data) > 2048:
            raise ValueError("Oversize ban result")
        return json.loads(data)
    finally:
        connection.close()


def check_operator_denial(tenant):
    # Use a new device identifier, never the permanent registration group.
    payload = json.dumps(dict(subject_kind="device", subject_id=str(uuid4()), reason="TEST denial"))
    for session, expected in ((None, 401), ("invalid.session.probe", 403)):
        headers = {"X-Tenant-ID": str(tenant), "Content-Type": "application/json"}
        if session:
            headers["Authorization"] = "Bearer " + session
        connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=8)
        try:
            connection.request("POST", "/api/v1/operator/bans", payload, headers)
            response = connection.getresponse()
            if response.status != expected or response.getheader("Cache-Control") != "no-store":
                raise ValueError("Unexpected operator ban denial")
        finally:
            connection.close()


if __name__ == "__main__":
    from user_service.registration_ban_fixture import GROUP, TENANT

    if os.environ.get("PLANE_STARTUP_MODE") != "staged":
        raise ValueError("Expected staged User")
    check(post, TENANT, GROUP)
    check_operator_denial(TENANT)
