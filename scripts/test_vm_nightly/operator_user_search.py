"""Check one known tenant user with an active ban through the full User API."""
from uuid import UUID


async def check(client, *, tenant, user, email, ban):
    tenant, user, ban = (str(UUID(value)) for value in (tenant, user, ban))
    for offset in (0, 1):
        reply = await client.get("/api/v1/operator/directory/users", headers={"X-Tenant-ID": tenant},
                                 params={"q": email, "limit": 1, "offset": offset}, follow_redirects=False)
        if reply.status_code != 200:
            raise AssertionError("Operator directory unavailable")
        page = reply.json()
        if (page["total"], page["limit"], page["offset"], len(page["items"])) != (1, 1, offset, 1 - offset):
            raise AssertionError("Unexpected directory pagination")
        if offset == 0:
            row, = page["items"]
            active = row["active_ban"]
            if (row["tenant_id"] != tenant or row["id"] != user or row["email"] != email
                    or not active or active["id"] != ban or active["tenant_id"] != tenant
                    or active["subject_kind"] != "user" or active["subject_id"] != user
                    or active["active"] is not True or active["lifted_at"] is not None):
                raise AssertionError("Unexpected directory subject or ban")
