# Member organization discovery

The isolated case `scripts.test_vm_nightly.member_organizations.check`
exercises [Plane #248](https://github.com/hyperme-sh/plane/pull/248)
through full User. Supply native and tenant-session clients for one
non-admin subject in a tenant with multiple organizations and exactly one
active membership. Pass the tenant ID and the expected organization with
`id`, `tenant_id` and `legal_name`. Both routes must return that organization,
exclude all others from the count and return an empty second page.
The staged User worker does not expose these routes.
