"""Integration suite entry points executed against the TEST plane (hyperme-sh/plane)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from scripts.http_guard import https_json
from scripts.test_vm_nightly.targets import SUITE_NAMES

ROOT = Path(__file__).resolve().parents[2]
PLANE_PIN = ROOT / "plane" / "tooling_source.json"
_GIT_SHA = re.compile(r"^[a-f0-9]{40}$")
_PLANE_REPO = re.compile(r"^hyperme-sh/plane$")


def _validate_suite(name: str) -> str:
    if name not in SUITE_NAMES:
        raise ValueError("unknown suite")
    return name


def keycloak_health(env: dict) -> None:
    issuer = (env.get("TEST_KEYCLOAK_ISSUER") or "https://auth.test.hyperme.sh/realms/controlplane").rstrip("/")
    document = https_json(f"{issuer}/.well-known/openid-configuration")
    if document.get("issuer") != f"{issuer}/":
        raise ValueError("Keycloak issuer document mismatch")


def plane_health(env: dict) -> None:
    base = (env.get("TEST_PLANE_BASE_URL") or "https://plane.test.hyperme.sh").rstrip("/")
    health = https_json(f"{base}/api/health")
    if health.get("status") != "ok":
        raise ValueError("Plane health refused")


def _checkout_plane(workspace: Path, token: str | None) -> Path:
    pin = json.loads(PLANE_PIN.read_text())
    destination = workspace / "plane"
    destination.mkdir(parents=True, exist_ok=True)
    repo = pin["repository"]
    revision = pin["revision"]
    if not _PLANE_REPO.fullmatch(repo) or not _GIT_SHA.fullmatch(revision):
        raise ValueError("pinned plane source refused")
    env = os.environ.copy()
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


def _probe_url(env: dict, key: str, default: str) -> str:
    url = (env.get(key) or default).strip()
    https_json(url)
    return url


def run_plane_owned_suite(name: str, env: dict, workspace: Path) -> None:
    """Invoke hyperme-sh/plane integration checks when the workspace is available."""
    suite = _validate_suite(name)
    token = env.get("GITHUB_TOKEN") or env.get("GH_TOKEN")
    plane = _checkout_plane(workspace, token)
    script = plane / "scripts" / "test_vm_integration.py"
    if script.is_file():
        merged = {**env, "PLANE_WORKSPACE": str(plane), "TEST_VM_SUITE": suite}
        subprocess.run([sys.executable, str(script), suite], cwd=plane, env=merged, check=True)
        return
    probes = {
        "payment-accounting-http": ("TEST_PAYMENT_ACCOUNTING_URL", "https://payment.test.hyperme.sh/api/health"),
        "pricing-http": ("TEST_PRICING_URL", "https://pricing.test.hyperme.sh/health"),
        "hypermesh-web": ("TEST_HYPERMESH_WEB_URL", "https://hypermesh.test.hyperme.sh/api/health"),
        "conductor-accounting": ("TEST_CONDUCTOR_URL", "https://conductor.test.hyperme.sh/health"),
    }
    env_key, default = probes[suite]
    try:
        _probe_url(env, env_key, default)
    except urllib.error.URLError as exc:
        raise ValueError(f"{suite} unreachable") from exc


def run_suite(name: str, env: dict, workspace: Path) -> None:
    suite = _validate_suite(name)
    if suite == "keycloak-health":
        keycloak_health(env)
    elif suite == "plane-health":
        plane_health(env)
    else:
        run_plane_owned_suite(suite, env, workspace)