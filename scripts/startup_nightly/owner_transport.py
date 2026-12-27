"""Synthetic TEST startup writes use the existing pinned forced SSH command."""
import hmac
import json
import re
import time

from scripts.ci_scheduler.contract import require_vpn_dispatch
from scripts.ci_scheduler.startup_gate import LANE, WORKFLOW_KEY
from scripts.test_vm_nightly.ssh_compose import remote_probe


def connect(environment):
    if environment.get("NIGHTLY_SUITE") not in ("startup-identity", "startup-consumers"):
        raise ValueError("Unexpected startup suite")
    require_vpn_dispatch(environment, lane=LANE, workflow_key=WORKFLOW_KEY)
    transport = {name: environment[name] for name in (
        "STACKS_TEST_SSH_TARGET", "STACKS_TEST_JUMP_HOST", "STACKS_TEST_KNOWN_HOSTS", "TEST_SSH_KEY"
    )}
    transport["RUNNER_TEMP"] = environment["TMPDIR"]
    if not all(value.strip() for value in transport.values()):
        raise ValueError("Private TEST transport unavailable")
    return transport


def reconcile(transport, owner, config, stamp, token):
    if (owner not in ("user", "auth", "acl") or config["binding"]["version"] != 2
            or not re.fullmatch("[0-9a-f]{64}", stamp) or not re.fullmatch("[0-9a-f]{64}", token)):
        raise ValueError("Expected a synthetic TEST owner request")
    issued = int(time.time())
    message = f"spanopticon-test-v1:{owner}:{stamp}:{issued}".encode()
    proof = hmac.digest(token.encode(), message, "sha256").hex()
    raw = remote_probe(transport, "startup-" + owner, startup_input=json.dumps(
        {"mapping_sha256": stamp, "issued": issued, "proof": proof}
    ))
    if len(raw.encode()) > 1024:
        raise ValueError("Unexpected startup response")
    person = config["binding"]["oidc"]["broker_subject"]
    expected = {"mapping_sha256": stamp, "person_id": person,
                "status": "bound" if owner == "auth" else "reconciled"}
    if owner == "auth":
        expected.update(broker_subject=person, tenant_id=config["owner"]["tenant_id"], permissions=[])
    if json.loads(raw) != expected:
        raise ValueError("Startup owner response differs from the staged identity")
    return expected
