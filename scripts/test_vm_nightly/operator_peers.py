"""Compare a known saved peer across independent operator clients."""
from uuid import UUID


async def check(first, second, *, tenant, peer, peer_tenant):
    tenant, peer = str(UUID(tenant)), str(UUID(peer))
    expected = None
    for client in (first, second):
        response = await client.get("/api/v1/operator/peers", headers={"X-Tenant-ID": tenant},
                                    follow_redirects=False)
        if response.status_code != 200 or response.headers.get("cache-control") != "no-store":
            raise AssertionError("Peer directory unavailable or cacheable")
        rows = response.json()["items"]
        if any(row["tenant_id"] != tenant for row in rows):
            raise AssertionError("Foreign peer record")
        matches = [row for row in rows if row["id"] == peer]
        if len(matches) != 1 or matches[0]["peer_tenant_id"] != peer_tenant:
            raise AssertionError("Missing or incorrect peer")
        if expected is not None and expected != matches[0]:
            raise AssertionError("Peer record changed between reads")
        expected = matches[0]
