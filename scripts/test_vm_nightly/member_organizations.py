"""Compare native and tenant-session reads in an isolated member fixture."""


async def check(native, scoped, *, tenant, organization):
    for offset in (0, 1):
        params = dict(limit=1, offset=offset)
        replies = [
            await native.get("/api/v1/authority/organizations", params=dict(params, tenant_id=tenant),
                             follow_redirects=False),
            await scoped.get("/api/v1/organizations", headers={"X-Tenant-ID": tenant},
                             params=params, follow_redirects=False),
        ]
        if replies[0].headers.get("cache-control") != "no-store":
            raise AssertionError("Native organization discovery must be uncached")
        expected = dict(params, total=1, items=[] if offset else [organization])
        if organization["tenant_id"] != tenant or any(
                reply.status_code != 200 or reply.json() != expected for reply in replies):
            raise AssertionError("Unexpected member organization page")
