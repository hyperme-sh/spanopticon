"""Read the two latest known entries of a quiet, isolated operator fixture."""
from uuid import UUID


async def check(client, *, tenant, newest, previous):
    tenant, newest, previous = (str(UUID(value)) for value in (tenant, newest, previous))
    if newest == previous:
        raise ValueError("Expected two different audit records")
    for offset, expected in enumerate((newest, previous)):
        reply = await client.get("/api/v1/operator/audit", headers={"X-Tenant-ID": tenant},
                                 params={"limit": 1, "offset": offset}, follow_redirects=False)
        if reply.status_code != 200:
            raise AssertionError("Operator audit unavailable")
        page = reply.json()
        if page["limit"] != 1 or page["offset"] != offset or len(page["items"]) != 1:
            raise AssertionError("Invalid audit pagination")
        row = page["items"][0]
        if row["id"] != expected or row["tenant_id"] != tenant:
            raise AssertionError("Incorrect audit scope or ordering")
