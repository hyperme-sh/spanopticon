# Tenant users

The [Plane directory](https://github.com/hyperme-sh/plane/pull/229) backs
User’s tenant list. The isolated case `scripts.test_vm_nightly.tenant_users.check`
takes scoped admin and non-admin User clients for the same tenant. Supply
the tenant ID string, a search term shared by two local users and a user
in another tenant, and the two local ID strings in email order. It checks
count-only access, both pages and the empty final page. Scheduling awaits
the scoped fixture and User deployment.
