# Operator directory

The [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
case `scripts.test_vm_nightly.operator_directory.check` requires a disposable
tenant, an authorized network administrator client, an empty group, a target
user and two distinct nonprivileged fixture roles. It adds membership twice,
checks the role through roster reads, changes it and restores the original
role before removing membership. The fixture owner disposes of the tenant.
Keep this case off shared TEST. See [Plane operations](https://github.com/hyperme-sh/plane/pull/137).
