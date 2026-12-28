# Operator peer reads

[HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
covers [Plane peer records](https://github.com/hyperme-sh/plane/pull/178).
Supply two authorized full User clients on independent workers and a known
fixture record to `scripts.test_vm_nightly.operator_peers.check`. The check
only lists peers. It neither creates records nor contacts a peer.
