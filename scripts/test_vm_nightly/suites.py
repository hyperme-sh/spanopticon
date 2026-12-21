"""Integration suite entry points executed against the TEST plane (hyperme-sh/plane)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLANE_PIN = ROOT / "plane" / "tooling_source.json"


def _urlopen_json(url: str, timeout: float = 15):
    request = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read(65536))


def keycloak_health(env: dict) -> None:
    issuer = (env.get("TEST_KEYCLOAK_ISSUER") or "https://auth.test.hyperme.sh/realms/controlplane").rstrip("/")
    document = _urlopen_json(f"{issuer}/.well-known/openid-configuration")
    if document.get("issuer") != f"{issuer}/":
        raise ValueError("Keycloak issuer document mismatch")


def plane_health(env: dict) -> None:
    base = (env.get("TEST_PLANE_BASE_URL") or "https://plane.test.hyperme.sh").rstrip("/")
    health = _urlopen_json(f"{base}/api/health")
    if health.get("status") != "ok":
        raise ValueError("Plane health refused")


def _checkout_plane(workspace: Path, token: str | None) -> Path:
    pin = json.loads(PLANE_PIN.read_text())
    destination = workspace / "plane"
    destination.mkdir(parents=True, exist_ok=True)
    repo = pin["repository"]
    revision = pin["revision"]
    env = os.environ.copy()
    if token:
        env["GIT_TERMINAL_PROMPT"] = "0"
    clone = ["git", "clone", "--depth", "1", f"https://github.com/{repo}.git", str(destination)]
    subprocess.run(clone, check=True, env=env)
    subprocess.run(["git", "fetch", "origin", revision, "--depth", "1"], cwd=destination, check=True, env=env)
    subprocess.run(["git", "checkout", "FETCH_HEAD"], cwd=destination, check=True, env=env)
    return destination


def run_plane_owned_suite(name: str, env: dict, workspace: Path) -> None:
    """Invoke hyperme-sh/plane integration checks when the workspace is available."""
    token = env.get("GITHUB_TOKEN") or env.get("GH_TOKEN")
    plane = _checkout_plane(workspace, token)
    script = plane / "scripts" / "test_vm_integration.py"
    if script.is_file():
        merged = {**env, "PLANE_WORKSPACE": str(plane), "TEST_VM_SUITE": name}
        subprocess.run([sys.executable, str(script), name], cwd=plane, env=merged, check=True)
        return
    # Contract fallback until plane publishes suite modules: reachability checks only.
    probes = {
        "payment-accounting-http": env.get("TEST_PAYMENT_ACCOUNTING_URL", "https://payment.test.hyperme.sh/api/health"),
        "pricing-http": env.get("TEST_PRICING_URL", "https://pricing.test.hyperme.sh/health"),
        "hypermesh-web": env.get("TEST_HYPERMESH_WEB_URL", "https://hypermesh.test.hyperme.sh/api/health"),
        "conductor-accounting": env.get("TEST_CONDUCTOR_URL", "https://conductor.test.hyperme.sh/health"),
    }
    url = probes.get(name)
    if not url:
        raise ValueError(f"unknown suite {name}")
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            if response.status >= 400:
                raise ValueError(f"{name} health HTTP {response.status}")
    except urllib.error.URLError as exc:
        raise ValueError(f"{name} unreachable at {url}") from exc


def run_suite(name: str, env: dict, workspace: Path) -> None:
    if name == "keycloak-health":
        keycloak_health(env)
    elif name == "plane-health":
        plane_health(env)
    else:
        run_plane_owned_suite(name, env, workspace)