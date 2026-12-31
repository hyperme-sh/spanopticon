# ACL policy round trip

For [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md),
the isolated TEST fixture calls `scripts.test_vm_nightly.acl_policy.check(client, tenant)`
with an authenticated policy manager and an ACL runtime using
[Plane policy storage](https://github.com/hyperme-sh/plane/pull/94).
Check denial, duplicate creation, list identity, permission and revocation
using a fresh subject and resource. Cleanup targets only that exact rule.
Keep this case out of the shared startup fixture. The isolated manager
binding and explicit Plane-backed deployment are pending.
