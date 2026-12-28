from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4

from scripts.test_vm_nightly.organization_links import check


class OrganizationLinksCase(IsolatedAsyncioTestCase):
    async def test_duplicate_and_cleanup_after_wrong_match(self):
        tenant, org, link = (str(uuid4()) for _ in range(3))
        fields = dict(provider="google", external_key="example.org")
        row = dict(**fields, tenant_id=tenant, id=link, organization_id=org)

        def reply(status, body=None):
            return SimpleNamespace(status_code=status, json=lambda: body)

        def client(matched):
            def create(*args, **kwargs):
                return reply(201, dict(kwargs["json"], id=org, tenant_id=tenant))

            rest = iter([reply(404), reply(201, row), reply(409), reply(200, matched),
                         reply(200, {"items": [row]}), reply(404)])

            def send(method, path, **kwargs):
                if method == "DELETE":
                    self.assertEqual(path, f"/api/v1/organizations/{org}/idp-links/{link}")
                    return reply(204)
                if path == "/api/v1/organizations":
                    return create(**kwargs)
                return next(rest)

            return SimpleNamespace(request=AsyncMock(side_effect=send))

        good = client(row)
        await check(good, tenant=tenant, **fields)
        self.assertEqual(good.request.await_count, 8)
        wrong = client(dict(row, organization_id=str(uuid4())))
        with self.assertRaisesRegex(AssertionError, "Sign-in"):
            await check(wrong, tenant=tenant, **fields)
        self.assertEqual(wrong.request.await_args.args[0], "DELETE")
