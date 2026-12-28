# Operator user search

[HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
covers [Plane directory search](https://github.com/hyperme-sh/plane/pull/156).
Supply an authorized full User client, isolated tenant, unique fixture email,
user ID and active ban ID to `scripts.test_vm_nightly.operator_user_search.check`.
It reads two pages without creating or lifting a ban.
