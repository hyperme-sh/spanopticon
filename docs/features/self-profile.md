# Tenant self profile

The isolated case `scripts.test_vm_nightly.self_profile.check` exercises
[Plane tenant-profile](https://github.com/hyperme-sh/plane/pull/241) through
full User. Supply two authenticated clients in the same tenant. One has a
user binding and the other is an authorized identity without a profile.
Pass the tenant ID, a different tenant ID and the bound user ID as strings.
The case checks an uncached active profile, refusal of a conflicting tenant
header and a missing profile. It needs no write access. The staged User
worker does not serve this route.
