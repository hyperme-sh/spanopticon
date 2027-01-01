"""Isolated fixture with a fresh unassigned user and one organization."""
from uuid import uuid4


async def check(admin, member, *, tenant, organization, user):
    options = dict(headers={"X-Tenant-ID": tenant}, follow_redirects=False)
    path = f"/api/v1/organizations/{organization}/members/{user}"

    async def verify(expected):
        body = dict(version=1, request_id=str(uuid4()), tenant_id=tenant, organization_id=organization,
                    action="organization.read")
        grant = await member.post("/api/v1/authority/check", json=body, **options)
        page = await member.get("/api/v1/organizations", **options)
        if grant.status_code != 200 or grant.json().get("allowed") is not expected:
            raise AssertionError("Unexpected membership authority")
        if page.status_code != 200 or page.json()["total"] != int(expected):
            raise AssertionError("Unexpected membership count")
        ids = [(row["tenant_id"], row["id"]) for row in page.json()["items"]]
        if ids != ([(tenant, organization)] if expected else []):
            raise AssertionError("Unexpected organization discovery")

    await verify(False)
    body = dict(user_id=user, role="member", can_purchase_leases=False)
    try:
        grant = await admin.put(path, json=body, **options)
        if grant.status_code != 200:
            raise AssertionError("Membership write failed")
        await verify(True)
    finally:
        revoke = await admin.delete(path, **options)
        if revoke.status_code != 204:
            raise AssertionError("Membership revocation failed")
    await verify(False)
