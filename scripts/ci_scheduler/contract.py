"""Fail-closed VPN scheduler dispatch contract for Spanopticon workflows."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from scripts.ci_scheduler.slots import MAIN_REF, REPO, WINDOW, nightly_slot

WORKFLOW_FILES = {
    "test-vm-nightly": "test-vm-nightly.yml",
    "startup-nightly": "startup-nightly.yml",
    "spanopticon-integration": "spanopticon-integration.yml",
}

LANE_WORKFLOW_KEYS = {
    "spanopticon-nightly": "test-vm-nightly",
    "spanopticon-startup-nightly": "startup-nightly",
    "spanopticon-integration": "spanopticon-integration",
}


def workflow_ref(workflow_key: str) -> str:
    return f"{REPO}/.github/workflows/{WORKFLOW_FILES[workflow_key]}@refs/heads/main"


def scheduler_dispatch(env: dict, *, workflow_key: str) -> bool:
    actor = env.get("CI_SCHEDULER_ACTOR_ID", "")
    return (
        re.fullmatch(r"[1-9][0-9]*", actor or "")
        and env.get("GITHUB_ACTOR_ID") == actor
        and env.get("GITHUB_ACTOR")
        and env.get("GITHUB_ACTOR") == env.get("GITHUB_TRIGGERING_ACTOR")
        and env.get("GITHUB_WORKFLOW_REF") == workflow_ref(workflow_key)
        and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    )


def require_vpn_dispatch(env: dict, *, lane: str, workflow_key: str) -> None:
    if env.get("GITHUB_ACTIONS") != "true":
        raise ValueError("scheduler-context-refused")
    if env.get("GITHUB_REPOSITORY") != REPO or env.get("GITHUB_REF") != MAIN_REF:
        raise ValueError("scheduler-repository-refused")
    if env.get("GITHUB_RUN_ATTEMPT") not in (None, "1", 1):
        raise ValueError("scheduler-attempt-refused")
    if env.get("CI_SCHEDULER_ENABLED") != "true":
        raise ValueError("scheduler-disabled")
    if env.get("CI_SCHEDULER_LANE") != lane:
        raise ValueError("scheduler-lane-refused")
    if workflow_key != LANE_WORKFLOW_KEYS.get(lane):
        raise ValueError("scheduler-lane-workflow-refused")
    if not scheduler_dispatch(env, workflow_key=workflow_key):
        raise ValueError("scheduler-identity-refused")
    slot = nightly_slot(env, lane)
    if slot is None:
        raise ValueError("scheduler-occurrence-refused")
    if env.get("CI_SCHEDULER_OCCURRENCE") != f"{lane}-{slot.strftime('%Y%m%dT%H%MZ')}":
        raise ValueError("scheduler-occurrence-mismatch")
    now = datetime.now(slot.tzinfo)
    if not (slot <= now <= slot + timedelta(seconds=WINDOW)):
        raise ValueError("scheduler-slot-refused")


def require_startup_suite(env: dict, suite: str) -> None:
    if env.get("NIGHTLY_SUITE") != suite:
        raise ValueError("scheduler-suite-refused")