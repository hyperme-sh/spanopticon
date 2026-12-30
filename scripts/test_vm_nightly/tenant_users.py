"""Read-only checks for a scoped User directory backed by Plane."""


async def check(admin, member, *, tenant, search, expected):
    """The search must match two local users and a foreign user in the fixture."""
    if not search.strip() or len(expected) != 2 or len(set(expected)) != 2:
        raise ValueError("Supply a search term and two distinct local IDs in email order")

    async def read(client, limit, offset):
        return await client.get("/api/v1/users", headers={"X-Tenant-ID": tenant},
                                params={"q": search, "limit": limit, "offset": offset},
                                follow_redirects=False)

    if (await read(member, 0, 0)).status_code != 403:
        raise AssertionError("Non-admin must not receive the directory count")
    for limit, offset, ids in [(0, 0, []), (1, 0, expected[:1]), (1, 1, expected[1:]), (1, 2, [])]:
        response = await read(admin, limit, offset)
        if response.status_code != 200:
            raise AssertionError("Tenant admin directory request failed")
        page = response.json()
        if (page["limit"] != limit or page["offset"] != offset or page["total"] != 2
                or [item["id"] for item in page["items"]] != list(ids)
                or any(item["tenant_id"] != tenant for item in page["items"])):
            raise AssertionError("Tenant directory scope, count or page differs")
