#!/usr/bin/env python3
"""Fail with actionable errors when intake mirror credentials are unset in CI."""
from __future__ import annotations

import os
import re

# The mirror job supplies these Infra-managed repository variables.
REQUIRED_VARS = (
    "ACR_NAME",
    "SPANOPTICON_INTAKE_ACR_CLIENT_ID",
    "AZURE_TENANT_ID",
    "AZURE_SUBSCRIPTION_ID",
)


def main() -> None:
    missing: list[str] = []
    for name in REQUIRED_VARS:
        if not os.environ.get(name, "").strip():
            missing.append(f"repository variable {name}")
    if missing:
        lines = [
            "Publish feedback intake TEST mirror prerequisites are not configured.",
            "Set the missing GitHub Actions configuration before azure/login runs:",
            *[f"  - {item}" for item in missing],
        ]
        raise SystemExit("\n".join(lines))
    if not re.fullmatch(r"[a-z0-9]{5,50}", os.environ["ACR_NAME"]):
        raise SystemExit("ACR_NAME must be a registry name without a host suffix or path")
    print("Intake mirror prerequisites are present.")


if __name__ == "__main__":
    main()