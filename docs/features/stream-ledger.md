# Storage stream ledger qualification

[HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
covers the [Plane stream contract](https://github.com/hyperme-sh/plane/blob/main/docs/features/stream-reservations.md).
The isolated TEST relay fixture calls `scripts.test_vm_nightly.stream_ledger.check(tenant, generation)`
in the Storage environment with a dedicated idle policy. It charges up to
30 seconds of publisher quota, races two admissions and checks pending and
final cleanup. No native media is started. Do not run against a shared tenant.
The scheduled runner has no isolated relay binding yet. Keep this case out
of the general TEST guest until that fixture exists.
