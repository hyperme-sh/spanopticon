# Group membership

[HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
uses [Plane #102](https://github.com/hyperme-sh/plane/pull/102) behind User.
The isolated fixture calls `scripts.test_vm_nightly.group_membership.check`
with an ACL-authenticated private User client, two distinct tenant UUID strings,
a group UUID string belonging to the first tenant, and the verified subjects of
an active member and a nonmember. It checks a grant, two denials and a conflicting
tenant header. No membership data is mutated. The case is not scheduled until
the fixture and User binding are available.

## Grant and revoke

The unscheduled `check_changes` case requires a disposable directory with an
exclusive, initially unassigned active user and group. Supply a User admin
client and a separate private ACL client, both targeting User, plus tenant,
user and group UUID strings and the verified subject. Two grant and removal
cycles must be immediately visible to the ACL lookup. Re-adding the same user
must produce a new membership ID. Discard the fixture after the case, including
on transport failures. Do not run this against shared directory entries.
