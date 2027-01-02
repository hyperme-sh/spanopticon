#!/usr/bin/env python3
"""Fail with actionable errors when mirror settings are unset in CI."""
from __future__ import annotations

import argparse
import os
import re

# The mirror job supplies these Infra-managed repository variables.
COMMON_VARS = (
    "ACR_NAME",
    "AZURE_TENANT_ID",
    "AZURE_SUBSCRIPTION_ID",
)
REQUIRED_VARS = (*COMMON_VARS, "SPANOPTICON_INTAKE_ACR_CLIENT_ID")


def main(genesis: bool = False) -> None:
    client = "SPANOPTICON_GENESIS_ACR_CLIENT_ID" if genesis else "SPANOPTICON_INTAKE_ACR_CLIENT_ID"
    image = "Genesis" if genesis else "Intake"
    missing: list[str] = []
    for name in (*COMMON_VARS, client):
        if not os.environ.get(name, "").strip():
            missing.append(f"repository variable {name}")
    if missing:
        lines = [
            f"{image} TEST mirror prerequisites are not configured.",
            "Set the missing GitHub Actions configuration before azure/login runs:",
            *[f"  - {item}" for item in missing],
        ]
        raise SystemExit("\n".join(lines))
    if not re.fullmatch(r"[a-z0-9]{5,50}", os.environ["ACR_NAME"]):
        raise SystemExit("ACR_NAME must be a registry name without a host suffix or path")
    print(f"{image} mirror prerequisites are present.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--genesis", action="store_true")
    main(parser.parse_args().genesis)
