"""Read a known organization with a tenant administrator client."""
from uuid import UUID


async def check(client, *, tenant, organization, legal_name):
    tenant, organization = str(UUID(tenant)), str(UUID(organization))
    expected = dict(id=organization, tenant_id=tenant, legal_name=legal_name)
    root = "/api/v1/organizations"

    async def read(path, **params):
        response = await client.get(path, headers={"X-Tenant-ID": tenant}, params=params, follow_redirects=False)
        if response.status_code != 200:
            raise AssertionError("Organization directory unavailable")
        return response.json()

    if await read(f"{root}/{organization}") != expected:
        raise AssertionError("Organization detail mismatch")
    for offset, items in enumerate(([expected], [])):
        page = await read(root, q=legal_name.swapcase(), limit=1, offset=offset)
        if page != dict(items=items, total=1, limit=1, offset=offset):
            raise AssertionError("Organization page mismatch")
