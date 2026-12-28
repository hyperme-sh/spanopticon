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


async def check_organization(client, *, tenant, organization, legal_name):
    """Read a uniquely named fixture through the operator organization directory."""
    expected = dict(tenant_id=str(UUID(tenant)), id=str(UUID(organization)), legal_name=legal_name)
    reply = await client.get("/api/v1/operator/directory/organizations",
                             headers={"X-Tenant-ID": expected["tenant_id"]},
                             params={"q": legal_name}, follow_redirects=False)
    if reply.status_code != 200 or reply.json() != {"items": [expected]}:
        raise AssertionError("Unexpected operator organization result")


async def check_console(operator, member, *, tenant, subject):
    """Compare a current network administrator with an ordinary tenant member."""
    headers = {"X-Tenant-ID": str(UUID(tenant))}
    for path in ("session", "plugins"):
        url = "/api/v1/operator/" + path
        denied = await member.get(url, headers=headers, follow_redirects=False)
        if denied.status_code != 403:
            raise AssertionError("Expected ordinary member refusal")
        reply = await operator.get(url, headers=headers, follow_redirects=False)
        if reply.status_code != 200 or reply.headers.get("cache-control") != "no-store":
            raise AssertionError("Operator metadata unavailable or cacheable")
        data = reply.json()
        if path == "session":
            if (data["tenant_id"] != headers["X-Tenant-ID"] or data["sub"] != subject
                    or data["operator_console"] is not True):
                raise AssertionError("Unexpected operator session")
        elif "plugins" not in data:
            raise AssertionError("Missing operator plugin registry")
