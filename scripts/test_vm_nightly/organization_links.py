"""Exercise User with a disposable tenant and an unlinked provider identity."""
from uuid import UUID, uuid4


async def check(client, *, tenant, provider, external_key):
    tenant = str(UUID(tenant))
    headers = {"X-Tenant-ID": tenant}
    root = "/api/v1/organizations"

    async def call(method, path, status, **kwargs):
        reply = await client.request(method, path, headers=headers, follow_redirects=False, **kwargs)
        if reply.status_code != status:
            raise AssertionError(f"Organization {method} expected {status}, got {reply.status_code}")
        if status in (200, 201):
            return reply.json()
        return None

    name = "org-" + uuid4().hex
    org = await call("POST", root, 201, json={"legal_name": name})
    key = str(UUID(org["id"]))
    if org != dict(id=key, tenant_id=tenant, legal_name=name):
        raise AssertionError("Organization scope mismatch")
    path = f"{root}/{key}/idp-links"
    match = root + "/idp-match"
    fields = dict(provider=provider, external_key=external_key)
    await call("GET", match, 404)
    link = await call("POST", path, 201, json=fields)
    identifier = str(UUID(link["id"]))
    if link != dict(id=identifier, tenant_id=tenant, organization_id=key, **fields):
        raise AssertionError("Unexpected provider link")
    try:
        await call("POST", path, 409, json=fields)
        if await call("GET", match, 200) != link:
            raise AssertionError("Sign-in resolved another organization")
        if await call("GET", path, 200) != {"items": [link]}:
            raise AssertionError("Unexpected organization links")
    finally:
        await call("DELETE", f"{path}/{identifier}", 204)
    await call("GET", match, 404)
