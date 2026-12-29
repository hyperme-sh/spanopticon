# Host tenant activity

For [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md),
the scenario checks [Plane-backed status](https://github.com/hyperme-sh/plane/pull/195)
through a full User worker. Supply a host-authenticated client and two
known tenants, one active on an enabled network and one disabled. The
scenario checks the response binding and no-store directive. The staged
User worker does not expose this operation.
