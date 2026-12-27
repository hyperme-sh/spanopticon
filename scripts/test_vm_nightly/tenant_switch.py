"""Read-only TEST acceptance inside the Auth container, after normal fixture prep."""
import http.client
import json
import os
import re
from uuid import uuid4

TENANT = "8f8e8d8c-7b6a-4a59-8c3d-2e1f0a9b8c7d"
PAYER = "305c5037-e850-5069-a782-b65ff6320d80"


def verify(call):
    expected = dict(user_id=PAYER, role_name="user", permissions=[], groups=[])
    for subject, result in ((PAYER, expected), (str(uuid4()), None), (PAYER, expected)):
        status, cache, data = call(dict(tenant_id=TENANT, user=dict(sub=subject)))
        if status != 200 or cache != "no-store" or data != result:
            raise ValueError("Unexpected current TEST tenant grant")


def main():
    token = os.environ.get("AUTH_IDENTITY_OWNER_TOKEN", "")
    if (os.getenv("KEYCLOAK_ISSUER") != "https://auth.test.hyperme.sh/realms/controlplane"
            or os.getenv("AUTH_IDENTITY_OWNER_URL") != "http://user:8000"
            or not re.fullmatch("[0-9a-f]{64}", token)):
        raise SystemExit("TEST Auth configuration required")

    def call(body):
        client = http.client.HTTPConnection("user", 8000, timeout=8)
        try:
            client.request("POST", "/api/v1/internal/identity/tenant-switch-current", json.dumps(body),
                           {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            response = client.getresponse()
            return response.status, response.getheader("Cache-Control"), json.loads(response.read(4096))
        finally:
            client.close()

    verify(call)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("TEST current tenant membership failed") from None
