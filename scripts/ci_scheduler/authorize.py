"""CLI admission for scheduled and on-demand Spanopticon workflows."""
from __future__ import annotations

import os

from scripts.ci_scheduler.startup_gate import LANE as STARTUP_LANE, require_startup_dispatch
from scripts.ci_scheduler.contract import LANE_WORKFLOW_KEYS, require_vpn_dispatch


def authorize(env: dict | None = None) -> None:
    environment = os.environ if env is None else env
    lane = environment.get("CI_SCHEDULER_LANE", "")
    if lane == STARTUP_LANE:
        return require_startup_dispatch(environment)
    workflow_key = LANE_WORKFLOW_KEYS.get(lane)
    if not workflow_key:
        raise ValueError("scheduler-lane-refused")
    require_vpn_dispatch(environment, lane=lane, workflow_key=workflow_key)


if __name__ == "__main__":
    try:
        authorize()
    except Exception:
        raise SystemExit("external-scheduler:authorization-refused") from None
