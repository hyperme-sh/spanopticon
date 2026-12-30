# Tenant role changes

The isolated case `scripts.test_vm_nightly.tenant_role.check` targets
[Plane #232](https://github.com/hyperme-sh/plane/pull/232) through User.
Supply an admin client and a member client, the tenant and disposable
member IDs, a local non-admin role and another tenant’s role. The member
starts without a role. The case checks denials, duplicate changes and
the returned assignment and removal. The fixture owner discards the
isolated tenant after each run, including failures. Keep this case off
shared environments.
