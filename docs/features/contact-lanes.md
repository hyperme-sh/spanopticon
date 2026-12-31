# ACL ciphertext transport qualification

For [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md),
the isolated TEST fixture calls `scripts.test_vm_nightly.contact_lanes.check(client)`
through the [ACL public routes](../s3rch-interfaces.md) backed by
[Plane migration 0071](https://github.com/hyperme-sh/plane/pull/97).
The case uses fresh opaque bytes, races writes against both rate limits,
retries at capacity and compares committed digests and bytes. Use a disposable
fixture with spare capacity. The case leaves 40 messages to expire.
Scheduled execution awaits the Plane-backed ACL deployment.
