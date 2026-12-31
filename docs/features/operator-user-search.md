# Operator user search

[HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
covers [Plane directory search](https://github.com/hyperme-sh/plane/pull/156).
Supply an authorized full User client, isolated tenant, unique fixture email,
user ID and active ban ID to `scripts.test_vm_nightly.operator_user_search.check`.
It reads two pages without creating or lifting a ban.

For [operator organization search](https://github.com/hyperme-sh/plane/pull/164),
call `check_organization` with the same authorized client, tenant, organization
ID and a legal name unique under substring search. It verifies the complete
public result without recording organization details.

For [console authority](https://github.com/hyperme-sh/plane/pull/174),
`check_console` uses two authenticated clients in the same scoped tenant.
The current network administrator must receive uncached session and plugin
metadata. An ordinary member must receive 403 on both reads.
