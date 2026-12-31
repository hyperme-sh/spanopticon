"""Read a fixture device's lifted and replacement bans through User."""
from uuid import UUID


async def check(client, *, tenant, device, lifted, active):
    tenant, device, lifted, active = (str(UUID(value)) for value in (tenant, device, lifted, active))
    if lifted == active:
        raise ValueError("Expected distinct bans")
    for kind in ("device", "group"):
        reply = await client.get("/api/v1/operator/bans", headers={"X-Tenant-ID": tenant},
                                 params={"subject_kind": kind, "subject_id": device}, follow_redirects=False)
        if reply.status_code != 200:
            raise AssertionError("Operator ban history unavailable")
        rows = reply.json()["items"]
        expected = [lifted, active] if kind == "device" else []
        if [row["id"] for row in rows] != expected:
            raise AssertionError("Unexpected history order or subject filter")
        if any(row["tenant_id"] != tenant or row["subject_id"] != device or row["subject_kind"] != kind
               or row["active"] is not (row["id"] == active) for row in rows):
            raise AssertionError("Incorrect operator ban scope or state")
