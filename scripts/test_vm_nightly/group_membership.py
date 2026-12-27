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


async def check_changes(admin, acl, *, tenant, user, group, subject):
    """Use only a disposable directory with an initially unassigned user."""
    from uuid import UUID

    headers = {"X-Tenant-ID": str(UUID(tenant))}
    path = f"/api/v1/users/{UUID(user)}/groups/{UUID(group)}"

    async def expect(member):
        reply = await acl.post(
            "/api/v1/internal/acl/group-membership", headers=headers,
            json={"tenant_id": tenant, "group_id": group, "subject": subject},
            follow_redirects=False,
        )
        if reply.status_code != 200 or reply.headers.get("cache-control") != "no-store":
            raise AssertionError("Expected a fresh membership decision")
        body = reply.json()
        if not isinstance(body, dict) or set(body) != {"member"} or body["member"] is not member:
            raise AssertionError("Membership changed unexpectedly")

    await expect(False)
    previous = None
    for _ in range(2):
        added = await admin.post(path, headers=headers, follow_redirects=False)
        if added.status_code != 201:
            raise AssertionError("Membership grant failed")
        try:
            current = UUID(added.json()["id"])
            if current == previous:
                raise AssertionError("Re-added membership reused its prior ID")
            previous = current
            await expect(True)
        finally:
            removed = await admin.delete(path, headers=headers, follow_redirects=False)
            if removed.status_code != 204:
                raise AssertionError("Membership removal failed")
        await expect(False)
