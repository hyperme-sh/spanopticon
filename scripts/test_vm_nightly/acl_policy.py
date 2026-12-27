"""Exercise a dedicated TEST tenant through the authenticated ACL API."""
from uuid import uuid4


async def check(client, tenant):
    """Client supplies the isolated policy manager's authenticated session."""
    path = "/api/v1/acl/policies"
    headers = {"X-Tenant-ID": str(tenant)}
    rule = ["user:" + str(uuid4()), "/fixture/" + uuid4().hex, "read"]
    body = {"ptype": "p", "rule": rule}

    async def decision(expected):
        response = await client.post("/api/v1/acl/enforce", headers=headers, json={
            "model": "rbac", "sub": rule[0], "obj": rule[1], "act": rule[2]})
        response.raise_for_status()
        if response.json().get("allow") is not expected:
            raise RuntimeError("Unexpected ACL policy decision")

    await decision(False)
    try:
        ids = []
        for _ in range(2):
            response = await client.post(path, headers=headers, json=body)
            response.raise_for_status()
            ids.append(response.json()["id"])
        response = await client.get(path, headers=headers)
        response.raise_for_status()
        matches = [row["id"] for row in response.json() if row["ptype"] == "p"
                   and [row[f"v{i}"] for i in range(6)] == rule + [None] * 3]
        if ids[0] != ids[1] or matches != [ids[0]]:
            raise RuntimeError("Expected one durable ACL policy")
        await decision(True)
    finally:
        response = await client.request("DELETE", path, headers=headers, json=body)
        response.raise_for_status()
    await decision(False)
