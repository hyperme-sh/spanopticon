"""Verify group creation and subsequent directory reads in an isolated tenant."""
from uuid import UUID, uuid4


async def check(client, *, tenant, role):
    headers = {"X-Tenant-ID": str(UUID(tenant))}
    fields = dict(name="directory-" + uuid4().hex, description="Group fixture", role_id=str(UUID(role)))
    path = "/api/v1/groups"
    created = await client.post(path, headers=headers, json=fields, follow_redirects=False)
    if created.status_code != 201:
        raise AssertionError("Group creation failed")
    group = created.json()
    key = UUID(group["id"])
    if not key.int or group != dict(fields, id=str(key), tenant_id=headers["X-Tenant-ID"]):
        raise AssertionError("Unexpected created group")
    duplicate = await client.post(path, headers=headers, json=dict(fields, description="changed"),
                                  follow_redirects=False)
    if duplicate.status_code != 409:
        raise AssertionError("Duplicate name accepted")
    detail = await client.get(f"{path}/{key}", headers=headers, follow_redirects=False)
    if detail.status_code != 200 or detail.json() != group:
        raise AssertionError("Created group changed after duplicate")
