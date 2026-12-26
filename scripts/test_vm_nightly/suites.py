"""Integration suite entry points executed against the TEST plane (hyperme-sh/plane)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from scripts.http_guard import https_json
from scripts.test_vm_nightly.ssh_compose import remote_probe
from scripts.test_vm_nightly.targets import SUITE_NAMES

ROOT = Path(__file__).resolve().parents[2]
PLANE_PIN = ROOT / "plane" / "tooling_source.json"
_GIT_SHA = re.compile(r"^[a-f0-9]{40}$")
_PLANE_REPO = re.compile(r"^hyperme-sh/plane$")
_PLANE_SUITES = frozenset({
    "payment-accounting-http",
    "pricing-http",
    "hypermesh-web",
    "conductor-accounting",
})


def _validate_suite(name: str) -> str:
    if name not in SUITE_NAMES:
        raise ValueError("unknown suite")
    return name


def _normalize_issuer(value: str) -> str:
    return (value or "").strip().rstrip("/") + "/"


def keycloak_health(env: dict) -> None:
    configured = (
        env.get("TEST_KEYCLOAK_ISSUER") or "https://auth.test.hyperme.sh/realms/controlplane"
    )
    issuer = configured.rstrip("/")
    document = https_json(f"{issuer}/.well-known/openid-configuration")
    if _normalize_issuer(document.get("issuer", "")) != _normalize_issuer(issuer):
        raise ValueError("Keycloak issuer document mismatch")


def plane_health(env: dict) -> None:
    if remote_probe(env, "plane-health").strip() != "ready":
        raise ValueError("Plane readiness failed on TEST")


def _checkout_plane(workspace: Path, token: str | None) -> Path:
    pin = json.loads(PLANE_PIN.read_text())
    destination = workspace / "plane"
    repo = pin["repository"]
    revision = pin["revision"]
    if not _PLANE_REPO.fullmatch(repo) or not _GIT_SHA.fullmatch(revision):
        raise ValueError("pinned plane source refused")
    if (destination / ".git").is_dir():
        return destination
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("plane checkout directory is not empty")
    destination.mkdir(parents=True, exist_ok=True)
    env = {"PATH": os.defpath, "GIT_TERMINAL_PROMPT": "0"}
    if token:
        env["GIT_TERMINAL_PROMPT"] = "0"
    clone_url = f"https://github.com/{repo}.git"
    subprocess.run(
        ["git", "clone", "--depth", "1", clone_url, str(destination)],
        check=True,
        env=env,
    )
    subprocess.run(
        ["git", "-C", str(destination), "fetch", "origin", revision, "--depth", "1"],
        check=True,
        env=env,
    )
    subprocess.run(
        ["git", "-C", str(destination), "checkout", "FETCH_HEAD"],
        check=True,
        env=env,
    )
    return destination


def run_plane_owned_suite(name: str, env: dict, workspace: Path) -> None:
    """Invoke hyperme-sh/plane integration checks for one suite."""
    suite = _validate_suite(name)
    if suite not in _PLANE_SUITES:
        raise ValueError("suite is not plane-owned")
    token = env.get("GITHUB_TOKEN") or env.get("GH_TOKEN")
    plane = _checkout_plane(workspace, token)
    script = plane / "scripts" / "test_vm_integration.py"
    if not script.is_file():
        raise ValueError(
            "hyperme-sh/plane scripts/test_vm_integration.py is unavailable at the pinned revision; "
            "qualify the owner harness in hyperme-sh/plane instead of substituting reachability checks"
        )
    evidence = remote_probe(env, suite)
    subprocess.run([sys.executable, "-I", str(script)], input=evidence, text=True,
                   cwd=plane, env={"TEST_VM_SUITE": suite}, check=True, timeout=30)


def run_suite(name: str, env: dict, workspace: Path) -> None:
    suite = _validate_suite(name)
    if suite == "keycloak-health":
        keycloak_health(env)
    elif suite == "plane-health":
        plane_health(env)
    else:
        run_plane_owned_suite(suite, env, workspace)