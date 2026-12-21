"""Fail with an explicit operator message when TEST-VM transport is not provisioned."""
from __future__ import annotations

from scripts.test_vm_nightly.targets import REQUIRED_ENV, RESOURCE_GROUP, VM_NAME


def missing_required(env: dict) -> list[str]:
    return [name for name in REQUIRED_ENV if not (env.get(name) or "").strip()]


def refuse_unprovisioned(env: dict) -> None:
    missing = missing_required(env)
    if missing:
        raise ValueError(
            "TEST-VM nightly refused: repository secrets or variables are not provisioned "
            f"for {VM_NAME} in {RESOURCE_GROUP}. Missing: {', '.join(missing)}. "
            "Declare the GitHub Environment bindings in FyberLabs/infra config YAML and "
            "load values from Key Vault into this repository before dispatching test-vm-nightly."
        )