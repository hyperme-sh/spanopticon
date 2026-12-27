"""Orchestrate TEST-VM nightly health and integration suites."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

from scripts.ci_scheduler.contract import require_vpn_dispatch
from scripts.test_vm_nightly import ssh_compose, suites
from scripts.test_vm_nightly.env_guard import refuse_unprovisioned
from scripts.test_vm_nightly.targets import SUITE_NAMES

WORKFLOW_KEY = "test-vm-nightly"
LANE = "spanopticon-nightly"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITE_NAMES, default=None)
    parser.add_argument("--skip-ssh", action="store_true")
    args = parser.parse_args()
    env = os.environ
    if env.get("GITHUB_REPOSITORY") == "hyperme-sh/spanopticon":
        require_vpn_dispatch(env, lane=LANE, workflow_key=WORKFLOW_KEY)
    refuse_unprovisioned(env)
    selected = (args.suite,) if args.suite else SUITE_NAMES
    results = {}
    with tempfile.TemporaryDirectory(prefix="test-vm-nightly-") as temporary:
        workspace = Path(temporary)
        if not args.skip_ssh:
            ssh_compose.assert_plane_services_running(env)
            results["plane-test-compose"] = "ok"
        if not args.skip_ssh and not args.suite:
            ssh_compose.check_registration_authority(env)
            results["host-registration-authority"] = "ok"
        for name in selected:
            try:
                suites.run_suite(name, env, workspace)
                results[name] = "ok"
            except Exception as exc:
                results[name] = type(exc).__name__
                print(json.dumps({"suite": name, "error": str(exc)}, sort_keys=True))
                return 1
    print(json.dumps({"status": "passed", "suites": results}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())