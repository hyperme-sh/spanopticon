import hashlib
import json


def configuration(raw, actor_key="primary-admin"):
    if actor_key not in {"primary-admin", "host-owner", "primary-payer"}:
        raise ValueError("Declared primary organization actors only")
    manifest = json.loads(raw)
    if (
        manifest.get("environment") != "test"
        or manifest.get("generation") != "test-reset-v1"
    ):
        raise ValueError("Fixed TEST fixture generation required")
    actor = next(a for a in manifest["accounts"] if a["key"] == actor_key)
    active = next(t for t in manifest["tenants"] if t["key"] == "active")
    stale = next(t for t in manifest["tenants"] if t["key"] == "isolation")
    org = next(o for o in manifest["organizations"] if o["key"] == "primary")
    if (
        not actor["enabled"]
        or not active["active"]
        or stale["active"]
        or active["id"] == stale["id"]
    ):
        raise ValueError(
            "Existing enabled admin and distinct active/isolation fixtures required"
        )
    return actor, dict(
        actor=actor["key"],
        subject=actor["id"],
        tenant=active,
        stale=stale,
        organization=org,
        generation=manifest["generation"],
        manifest_sha256=hashlib.sha256(raw).hexdigest(),
        role="org:admin" if actor_key == "primary-admin" else "org:member",
        expected_host=actor_key == "host-owner",
    )
