#!/usr/bin/env python3
"""Apply queued TEST-channel rollouts after channel holds drain."""


def apply_queue(g, queue, prepared=None):
    """Roll out queued services and verify owner channel health before returning."""
    if not queue:
        return {}
    prepared = prepared or {}
    record, contents = g.load_bundle()
    owners, public, stage = g.validate_bundle(record, contents)
    plane = g.installed_module("plane-channel")
    applied = {}
    for service in sorted(queue):
        revision = queue[service]
        candidate = prepared.get(service)
        if candidate is None or candidate.get("image_id") != revision:
            candidate = g.pull_owner_channel(service, record, track=False)
        current = candidate.get("image_id")
        if current != revision:
            if not current:
                raise RuntimeError("rollout-revision-mismatch")
            revision = current
            queue[service] = current
        g.verify_database_lineage(g.decode(contents["seed-receipt.json"]))
        plane.rollout(g, record, contents, candidate, service=service)
        record, contents = g.load_bundle()
        owners, public, stage = g.validate_bundle(record, contents)
        configured = owners["services"].get(service, {}).get("image", "")
        if g.owner_channel_needs_rollout(
            service, configured, candidate, record, contents
        ):
            raise RuntimeError("rollout-health-" + service)
        applied[service] = revision
    return applied
