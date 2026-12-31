"""Admission for startup nightly modules (scheduled, on-demand TEST or ephemeral CI)."""
from __future__ import annotations

from scripts.ci_scheduler.contract import require_startup_suite, require_vpn_dispatch, workflow_ref

REPO = "hyperme-sh/spanopticon"
MAIN_REF = "refs/heads/main"
LANE = "spanopticon-startup-nightly"
WORKFLOW_KEY = "startup-nightly"


def require_startup_dispatch(env: dict) -> None:
    """A manual TEST run has no scheduler occurrence, including on GitHub reruns."""
    if env.get("STARTUP_FULL_TEST") != "true":
        require_vpn_dispatch(env, lane=LANE, workflow_key=WORKFLOW_KEY)
        return
    if not (
        env.get("GITHUB_ACTIONS") == "true"
        and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and env.get("GITHUB_REPOSITORY") == REPO
        and env.get("GITHUB_REF") == MAIN_REF
        and env.get("GITHUB_WORKFLOW_REF") == workflow_ref(WORKFLOW_KEY)
        and env.get("CI_SCHEDULER_LANE") == LANE
        and env.get("CI_SCHEDULER_OCCURRENCE") == ""
    ):
        raise ValueError("startup-test-dispatch-refused")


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
    require_startup_dispatch(env)
