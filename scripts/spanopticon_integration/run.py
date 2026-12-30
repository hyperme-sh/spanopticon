"""Hourly integration suites on the TEST plane (hyperme-sh/plane)."""
from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path

from scripts.ci_scheduler.contract import require_vpn_dispatch
from scripts.test_vm_nightly import suites
from scripts.test_vm_nightly.ssh_compose import integration_lock
from scripts.test_vm_nightly.env_guard import refuse_unprovisioned

LANE = "spanopticon-integration"
WORKFLOW_KEY = "spanopticon-integration"

INTEGRATION_SUITES = (
    "payment-history",
    "payment-usage",
    "payment-lease",
    "payment-invoice",
    "payment-obligations",
    "payment-obligation-rails",
    "payment-bank-journal",
    "payment-refund-journal",
    "payment-transfer-journal",
    "payment-capture-journal",
    "payment-usd-status",
    "payment-payouts",
    "payment-accounting-http",
    "pricing-http",
    "hypermesh-web",
    "conductor-accounting",
    "keycloak-health",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=INTEGRATION_SUITES, default=None)
    args = parser.parse_args()
    env = os.environ
    if env.get("GITHUB_REPOSITORY") == "hyperme-sh/spanopticon":
        require_vpn_dispatch(env, lane=LANE, workflow_key=WORKFLOW_KEY)
    refuse_unprovisioned(env)
    selected = (args.suite,) if args.suite else INTEGRATION_SUITES
    results = {}
    with integration_lock(env), tempfile.TemporaryDirectory(prefix="spanopticon-integration-") as temporary:
        workspace = Path(temporary)
        return suites.run_selected(selected, env, workspace, results)


if __name__ == "__main__":
    raise SystemExit(main())