"""CLI admission for scheduler-dispatched Spanopticon workflows."""
from __future__ import annotations

import os

from scripts.ci_scheduler.contract import LANE_WORKFLOW_KEYS, require_vpn_dispatch


def authorize(env: dict | None = None) -> None:
    environment = os.environ if env is None else env
    lane = environment.get("CI_SCHEDULER_LANE", "")
    workflow_key = LANE_WORKFLOW_KEYS.get(lane)
    if not workflow_key:
        raise ValueError("scheduler-lane-refused")
    require_vpn_dispatch(environment, lane=lane, workflow_key=workflow_key)


if __name__ == "__main__":
    try:
        authorize()
    except Exception:
        raise SystemExit("external-scheduler:authorization-refused") from None