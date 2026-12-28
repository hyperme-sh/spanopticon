# Operator ban history

[HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
covers [Plane history](https://github.com/hyperme-sh/plane/pull/148).
Supply an authorized full User client, isolated tenant and device with
exactly one lifted ban followed by one active ban to
`scripts.test_vm_nightly.operator_ban_history.check`. The check also
requires an empty group result for the same ID. It never changes a ban.
