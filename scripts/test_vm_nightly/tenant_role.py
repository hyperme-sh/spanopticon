"""Exercise role changes on a disposable, initially roleless fixture member."""
from uuid import UUID


async def check(admin, member, *, tenant, user, role, foreign_role):
    tenant, user, role, foreign_role = (str(UUID(str(value))) for value in (tenant, user, role, foreign_role))
    if role == foreign_role:
        raise ValueError("Two distinct fixture roles required")

    async def change(client, operation, target, status):
        reply = await client.patch(f"/api/v1/users/{user}/{operation}_role",
                                   headers={"X-Tenant-ID": tenant}, json={"role_id": target},
                                   follow_redirects=False)
        if reply.status_code != status:
            raise AssertionError("Unexpected tenant role decision")
        if status == 202:
            data = reply.json()
            if (data["tenant_id"] != tenant or data["id"] != user
                    or data["role_id"] != (role if operation == "assign" else None)):
                raise AssertionError("Incorrect updated tenant user")

    await change(member, "assign", role, 403)
    await change(admin, "assign", foreign_role, 404)
    await change(admin, "assign", role, 202)
    await change(admin, "assign", role, 409)
    await change(member, "remove", role, 403)
    await change(admin, "remove", foreign_role, 409)
    await change(admin, "remove", role, 202)
    await change(admin, "remove", role, 409)
