"""Check a private User endpoint with the isolated fixture's ACL client."""


async def check(client, *, tenant, other_tenant, group, subject, nonmember):
    if tenant == other_tenant or subject == nonmember:
        raise ValueError("Distinct fixture tenants and subjects required")

    async def lookup(scope, identity, expected, *, header=None):
        reply = await client.post(
            "/api/v1/internal/acl/group-membership",
            headers={"X-Tenant-ID": header or scope},
            json={"tenant_id": scope, "group_id": group, "subject": identity},
            follow_redirects=False,
        )
        if expected is None:
            if reply.status_code != 403:
                raise AssertionError("Mismatched membership scope must be rejected")
            return
        if reply.status_code != 200 or reply.headers.get("cache-control") != "no-store":
            raise AssertionError("Expected an uncached membership decision")
        body = reply.json()
        if not isinstance(body, dict) or set(body) != {"member"} or body["member"] is not expected:
            raise AssertionError("Incorrect membership decision")

    await lookup(tenant, subject, True)
    await lookup(tenant, nonmember, False)
    await lookup(other_tenant, subject, False)
    await lookup(tenant, subject, None, header=other_tenant)
