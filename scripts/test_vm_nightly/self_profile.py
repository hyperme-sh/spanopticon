"""Verify a bound tenant identity and an unbound subject through full User."""


async def check(member, unbound, *, tenant, other_tenant, user):
    if tenant == other_tenant:
        raise ValueError("Distinct fixture tenants required")

    async def read(client, scope, expected):
        reply = await client.get("/api/v1/me/profile", headers={"X-Tenant-ID": scope}, follow_redirects=False)
        if reply.status_code != expected:
            raise AssertionError("Unexpected profile decision")
        if expected == 200:
            profile = reply.json()
            if (reply.headers.get("cache-control") != "no-store" or profile["id"] != user
                    or profile["tenant_id"] != tenant or profile["is_active"] is not True
                    or profile["deleted_at"] is not None or "keycloak_sub" in profile or "password" in profile):
                raise AssertionError("Unexpected tenant profile")

    await read(member, tenant, 200)
    await read(member, other_tenant, 403)
    await read(unbound, tenant, 404)
