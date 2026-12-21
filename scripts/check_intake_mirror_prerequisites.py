#!/usr/bin/env python3
"""Fail with actionable errors when intake mirror credentials are unset in CI."""
from __future__ import annotations

import os
import sys

# Workflow passes repository variables into env names below via a prior step.
REQUIRED_VARS = (
    "SPANOPTICON_INTAKE_ACR_CLIENT_ID",
    "AZURE_TENANT_ID",
    "AZURE_SUBSCRIPTION_ID",
)
REQUIRED_SECRETS = ("INFRA_TEST_DISPATCH_TOKEN",)


def main() -> None:
    missing: list[str] = []
    for name in REQUIRED_VARS:
        if not os.environ.get(name, "").strip():
            missing.append(f"repository variable {name}")
    for name in REQUIRED_SECRETS:
        if not os.environ.get(name, "").strip():
            missing.append(f"repository secret {name}")
    if missing:
        lines = [
            "Publish feedback intake TEST mirror prerequisites are not configured.",
            "Set the missing GitHub Actions configuration before azure/login runs:",
            *[f"  - {item}" for item in missing],
        ]
        raise SystemExit("\n".join(lines))
    print("Intake mirror prerequisites are present.")


if __name__ == "__main__":
    main()