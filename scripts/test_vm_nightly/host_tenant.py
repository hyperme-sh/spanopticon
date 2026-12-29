"""Check tenant activity through the full User host-authority interface."""
from uuid import UUID, uuid4


async def check(client, *, active_tenant, inactive_tenant):
    active, inactive = str(UUID(str(active_tenant))), str(UUID(str(inactive_tenant)))
    if active == inactive:
        raise ValueError("Distinct tenant fixtures required")
    for tenant, expected in ((active, True), (inactive, False)):
        query = dict(version=1, operation="tenant-active", tenant_id=tenant, request_id=str(uuid4()))
        response = await client.post("/api/v1/internal/host-authority", json=query,
                                     headers={"X-Tenant-ID": tenant}, follow_redirects=False)
        if response.status_code != 200 or response.headers.get("cache-control") != "no-store":
            raise AssertionError("Host tenant fact unavailable or cacheable")
        data = response.json()
        if (any(data.get(key) != value for key, value in query.items())
                or data.get("active") is not expected):
            raise AssertionError("Incorrect or mismatched host tenant fact")
