"""Use isolated, authenticated clients with declared tenant bindings."""


async def check(member, unbound, *, expected):
    if not expected or not any(not item["network_admin"] for item in expected):
        raise AssertionError("A profile-backed context is required")
    for client, tenants in ((member, expected), (unbound, [])):
        reply = await client.get("/api/v1/authority/contexts", follow_redirects=False)
        if (reply.status_code != 200 or reply.headers.get("cache-control") != "no-store"
                or reply.json() != {"tenants": tenants}):
            raise AssertionError("Unexpected tenant discovery response")
