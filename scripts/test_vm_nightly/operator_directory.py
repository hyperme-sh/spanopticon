"""Check operator edits using disposable, non-privileged directory objects."""
from uuid import UUID


async def check(client, *, tenant, user, group, group_name, role, original_role):
    tenant, user, group, role, original_role = (
        str(UUID(value)) for value in (tenant, user, group, role, original_role)
    )
    if role == original_role:
        raise ValueError("Use distinct fixture roles")
    headers = {"X-Tenant-ID": tenant}
    root = f"/api/v1/operator/users/{user}/"

    async def edit(action, expected, **fields):
        response = await client.post(root + action, headers=headers, follow_redirects=False,
                                     json=dict(fields, reason="Isolated directory verification"))
        if response.status_code != 200 or response.json() != dict(expected, user_id=user):
            raise AssertionError("Operator edit response mismatch")

    async def roster(expected):
        response = await client.get(f"/api/v1/groups/{group}/members", headers=headers, follow_redirects=False)
        if response.status_code != 200:
            raise AssertionError("Cannot read isolated roster")
        page = response.json()
        rows = [(item["user_id"], item["group_id"], item["role_id"]) for item in page["items"]]
        if page["total"] != len(expected) or rows != expected:
            raise AssertionError("Unexpected operator roster")

    await roster([])
    try:
        for _ in range(2):
            await edit("membership", dict(group=group_name, op="add"), group_name=group_name, op="add")
        await roster([(user, group, original_role)])
        try:
            await edit("role", dict(role_id=role), role_id=role)
            await roster([(user, group, role)])
        finally:
            await edit("role", dict(role_id=original_role), role_id=original_role)
    finally:
        await edit("membership", dict(group=group_name, op="remove"), group_name=group_name, op="remove")
    await roster([])
