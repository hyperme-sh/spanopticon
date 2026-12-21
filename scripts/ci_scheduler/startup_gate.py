"""Admission for startup nightly modules (VPN dispatch or ephemeral CI)."""
from __future__ import annotations

from scripts.ci_scheduler.contract import require_startup_suite, require_vpn_dispatch

REPO = "hyperme-sh/spanopticon"
MAIN_REF = "refs/heads/main"
LANE = "spanopticon-startup-nightly"
WORKFLOW_KEY = "startup-nightly"


def ephemeral_admitted(env: dict, *, suite: str) -> bool:
    return (
        env.get("GITHUB_ACTIONS") == "true"
        and env.get("GITHUB_REPOSITORY") == REPO
        and env.get("GITHUB_REF") == MAIN_REF
        and env.get("NIGHTLY_MODE") == "ephemeral"
        and env.get("NIGHTLY_SUITE") == suite
    )


def require_startup_nightly(env: dict, *, suite: str) -> None:
    require_startup_suite(env, suite)
    if ephemeral_admitted(env, suite=suite):
        return
    require_vpn_dispatch(env, lane=LANE, workflow_key=WORKFLOW_KEY)