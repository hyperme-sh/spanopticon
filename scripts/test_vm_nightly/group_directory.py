"""Check both directory views using an authorized, isolated User fixture."""
from uuid import UUID


async def check(client, *, tenant, group, users):
    """The group contains two users in email order. Each belongs only to this group."""
    tenant, group = str(UUID(tenant)), str(UUID(group))
    members = [str(UUID(user)) for user in users]
    if len(members) != 2 or len(set(members)) != 2:
        raise ValueError("Two distinct group members required")

    async def page(path, **params):
        response = await client.get("/api/v1/" + path, headers={"X-Tenant-ID": tenant},
                                    params=params, follow_redirects=False)
        if response.status_code != 200:
            raise AssertionError("Directory request failed")
        return response.json()

    for offset in range(3):
        roster = await page(f"groups/{group}/members", limit=1, offset=offset)
        if (roster["total"], roster["limit"], roster["offset"]) != (2, 1, offset):
            raise AssertionError("Incorrect membership pagination")
        expected = [(user, group) for user in members[offset:offset + 1]]
        if [(row["user_id"], row["group_id"]) for row in roster["items"]] != expected:
            raise AssertionError("Incorrect group roster")
    for user in members:
        groups = await page(f"users/{user}/groups")
        if groups["total"] != 1 or [(g["id"], g["tenant_id"]) for g in groups["items"]] != [(group, tenant)]:
            raise AssertionError("Group assignment differs from roster")
    detail = await page(f"groups/{group}")
    if detail != groups["items"][0]:
        raise AssertionError("Group detail differs from assignment")
    query = detail["name"].swapcase()
    for offset, expected_items in enumerate(([detail], [])):
        result = await page("groups", q=query, limit=1, offset=offset)
        if result != dict(items=expected_items, total=1, limit=1, offset=offset):
            raise AssertionError("Group search differs from detail")
