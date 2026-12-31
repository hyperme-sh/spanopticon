# Group membership

[HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
uses [Plane #102](https://github.com/hyperme-sh/plane/pull/102) behind User.
The isolated fixture calls `scripts.test_vm_nightly.group_membership.check`
with an ACL-authenticated private User client, two distinct tenant UUID strings,
a group UUID string belonging to the first tenant, and the verified subjects of
an active member and a nonmember. It checks a grant, two denials and a conflicting
tenant header. No membership data is mutated. The case is not scheduled until
the fixture and User binding are available.
