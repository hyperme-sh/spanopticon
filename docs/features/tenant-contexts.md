# Tenant discovery

Supply isolated signed clients for a member and an unbound identity in a
fixture with at least two active tenants. Pass the exact visible contexts in
tenant ID order to `scripts.test_vm_nightly.tenant_contexts.check`. The member
must have a profile-backed context and the unbound identity must see none.
Keep this check off shared TEST until its fixture is available.
