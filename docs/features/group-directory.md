# Group directory

The [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
case `scripts.test_vm_nightly.group_directory.check` uses an authorized User
admin client with a disposable tenant and group. Supply exactly two user IDs
in email order. Both users belong only to this group. The case compares
one-member pages and the empty trailing page with each user's group list.
It does not change directory data or log email addresses. It remains
unscheduled pending User adoption and fixture availability.

Use a unique ASCII group name without wildcard characters and no other
matching names or descriptions in the tenant. The case checks the assignment
against group detail, then searches with reversed case and checks the first
and empty trailing pages against [Plane search](https://github.com/hyperme-sh/plane/pull/123).
