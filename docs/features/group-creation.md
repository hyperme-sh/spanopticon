# Group creation

The [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
case `scripts.test_vm_nightly.group_creation.check` requires an administrator
client, a disposable tenant and a tenant-local role. It creates a group through
User, attempts a duplicate name with a different description and checks the
original through group detail. The fixture owner disposes of the tenant.
Keep this case off shared tenants. It depends on
[Plane group creation](https://github.com/hyperme-sh/plane/pull/126).
