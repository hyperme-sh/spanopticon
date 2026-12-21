"""Reject GitHub on.schedule triggers and enforce VPN scheduler workflow contracts."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

REPO = "hyperme-sh/spanopticon"
SCHEDULER_WORKFLOWS = (
    "test-vm-nightly.yml",
    "startup-nightly.yml",
    "spanopticon-integration.yml",
)
OTHER_GUARDED_WORKFLOWS = (
    "keycloak-realm-bootstrap.yml",
)
SCHEDULE = re.compile(r"(?m)^\s*schedule\s*:")
FORK_GUARD = re.compile(r"github\.repository\s*==\s*['\"]hyperme-sh/spanopticon['\"]")
RUN_NAME = re.compile(r"run-name:\s*external:\$\{\{\s*inputs\.scheduler_occurrence\s*\}\}")
SCHEDULER_INPUT = re.compile(r"scheduler_occurrence:")
EXTERNAL_ACTOR = re.compile(r"CI_SCHEDULER_ACTOR_ID:\s*\$\{\{\s*vars\.EXTERNAL_CI_ACTOR_ID\s*\}\}")


def check(root: Path) -> list[str]:
    errors = []
    workflow_dir = root / ".github" / "workflows"
    for path in sorted(workflow_dir.glob("*.yml")) + sorted(workflow_dir.glob("*.yaml")):
        text = path.read_text()
        if SCHEDULE.search(text):
            errors.append(f"{path.relative_to(root)}: on.schedule is forbidden")
    for name in SCHEDULER_WORKFLOWS:
        path = workflow_dir / name
        if not path.is_file():
            errors.append(f"missing scheduler workflow {name}")
            continue
        text = path.read_text()
        for label, pattern in (
            ("fork guard", FORK_GUARD),
            ("run-name external occurrence", RUN_NAME),
            ("scheduler_occurrence input", SCHEDULER_INPUT),
            ("EXTERNAL_CI_ACTOR_ID", EXTERNAL_ACTOR),
        ):
            if not pattern.search(text):
                errors.append(f"{path.relative_to(root)}: missing {label}")
        if "workflow_dispatch" not in text:
            errors.append(f"{path.relative_to(root)}: must be workflow_dispatch entry")
    for name in OTHER_GUARDED_WORKFLOWS:
        path = workflow_dir / name
        if not path.is_file():
            errors.append(f"missing workflow {name}")
            continue
        text = path.read_text()
        if SCHEDULE.search(text):
            errors.append(f"{path.relative_to(root)}: on.schedule is forbidden")
        if not FORK_GUARD.search(text):
            errors.append(f"{path.relative_to(root)}: missing repository fork guard")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    errors = check(args.root)
    for line in errors:
        print(line)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())