# Organization provider links

The [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
case `scripts.test_vm_nightly.organization_links.check` needs a disposable
tenant and a signed-in administrator with a verified, unlinked provider
organization. Supply its provider and normalized key. The case creates an
organization through User, links it, checks duplicate handling and sign-in
matching, removes the link and verifies the match disappeared. The fixture
owner disposes of the tenant. Keep this case off shared TEST.
See [Plane operations](https://github.com/hyperme-sh/plane/pull/132).
