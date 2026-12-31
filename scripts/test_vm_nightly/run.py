"""Orchestrate TEST-VM nightly health and integration suites."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import os
import subprocess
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
    parser.add_argument("--suite", choices=(*SUITE_NAMES, "storage-group-registry"), default=None)
    parser.add_argument("--skip-ssh", action="store_true")
    args = parser.parse_args()
    env = os.environ
    if env.get("GITHUB_REPOSITORY") == "hyperme-sh/spanopticon":
        require_vpn_dispatch(env, lane=LANE, workflow_key=WORKFLOW_KEY)
    refuse_unprovisioned(env)
    selected = (args.suite,) if args.suite else SUITE_NAMES
    results = {}
    access = nullcontext() if args.skip_ssh else ssh_compose.integration_lock(env)
    with access, tempfile.TemporaryDirectory(prefix="test-vm-nightly-") as temporary:
        workspace = Path(temporary)
        if not args.skip_ssh:
            ssh_compose.assert_plane_services_running(env)
            if not args.suite:
                for name, check in (
                    ("existing-host-membership", ssh_compose.check_host_setup),
                    ("host-registration-authority", ssh_compose.check_registration_authority),
                ):
                    try:
                        check(env)
                    except (ValueError, OSError, subprocess.SubprocessError):
                        results[name] = "failed"
                    else:
                        results[name] = "ok"
            results["plane-test-compose"] = "ok"
        return suites.run_selected(selected, env, workspace, results)


if __name__ == "__main__":
    raise SystemExit(main())