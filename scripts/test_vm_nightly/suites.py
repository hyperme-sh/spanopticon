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
_RELEASE = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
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


def _checkout_plane(workspace: Path, tag: str) -> Path:
    pin = json.loads(PLANE_PIN.read_text())
    repo = pin["repository"]
    if (not _PLANE_REPO.fullmatch(repo) or not _RELEASE.fullmatch(tag)
            or pin["version_source"] != "plane-test"):
        raise ValueError("Plane TEST release required")
    destination = workspace / tag
    env = {"PATH": os.defpath, "GIT_TERMINAL_PROMPT": "0"}
    if not destination.exists():
        subprocess.run(["git", "init", "--quiet", str(destination)], check=True, env=env)
        subprocess.run(["git", "-C", str(destination), "fetch", "--depth=1",
                        f"https://github.com/{repo}.git", f"refs/tags/{tag}:refs/tags/{tag}"],
                       check=True, env=env, timeout=120)
        subprocess.run(["git", "-C", str(destination), "checkout", "--detach", f"refs/tags/{tag}"],
                       check=True, env=env)
    return destination


def run_plane_owned_suite(name: str, env: dict, workspace: Path) -> None:
    """Invoke hyperme-sh/plane integration checks for one suite."""
    suite = _validate_suite(name)
    if suite not in _PLANE_SUITES:
        raise ValueError("suite is not plane-owned")
    tag = remote_probe(env, "plane-version").strip()
    plane = _checkout_plane(workspace, tag)
    script = plane / "scripts" / "test_vm_integration.py"
    if not script.is_file():
        raise ValueError(
            "hyperme-sh/plane scripts/test_vm_integration.py is unavailable at the pinned revision; "
            "qualify the owner harness in hyperme-sh/plane instead of substituting reachability checks"
        )
    version, separator, evidence = remote_probe(env, suite).partition("\n")
    if not separator or version != tag:
        raise ValueError("Plane release changed during TEST suite")
    subprocess.run([sys.executable, "-I", str(script)], input=evidence, text=True,
                   cwd=plane, env={"TEST_VM_SUITE": suite}, check=True, timeout=30)


def payment_history(env: dict) -> str:
    """The TEST guest runs the Payment client. Keep secrets and records there."""
    outcome = remote_probe(env, "payment-history")
    if outcome == "history-empty\n":
        status = "empty-list"
    elif outcome == "history-detail\n":
        status = "detail-and-isolation"
    else:
        raise ValueError("Unexpected TEST billing history result")
    # Preserve coverage even if an unrelated later suite fails.
    print(json.dumps({"suite": "payment-history", "coverage": status}))
    return status


def run_suite(name: str, env: dict, workspace: Path) -> str:
    suite = _validate_suite(name)
    if suite == "payment-history":
        return payment_history(env)
    if suite in ("payment-refund-journal", "payment-bank-journal", "payment-transfer-journal",
                 "payment-capture-journal"):
        kind = suite.split("-")[1]
        if remote_probe(env, suite) != f"{kind}-journal-miss-verified\n":
            raise ValueError(f"Unexpected TEST {kind} journal result")
        status = "denial-and-journal-miss"
        print(json.dumps({"suite": suite, "coverage": status}))
        return status
    if suite == "payment-usd-status":
        if remote_probe(env, suite) != "usd-status-miss-verified\n":
            raise ValueError("Unexpected TEST USD status result")
        status = "denial-and-usd-status-miss"
        print(json.dumps({"suite": suite, "coverage": status}))
        return status
    if suite == "payment-payouts":
        if remote_probe(env, suite) != "payouts-read-verified\n":
            raise ValueError("Unexpected TEST payout result")
        status = "browser-denial-and-scoped-list"
        print(json.dumps({"suite": suite, "coverage": status}))
        return status
    if suite == "payment-obligation-rails":
        outcomes = {
            "obligations-empty\n": "denial-both-reads-empty",
            "obligations-usd-only\n": "denial-both-reads-usd-rows-only",
            "obligations-usdc-only\n": "denial-both-reads-usdc-rows-only",
            "obligations-both\n": "denial-both-reads-usd-and-usdc-rows",
        }
        status = outcomes.get(remote_probe(env, suite))
        if status is None:
            raise ValueError("Unexpected TEST payout method result")
        print(json.dumps({"suite": suite, "coverage": status}))
        return status
    if suite == "payment-obligations":
        if remote_probe(env, suite) != "obligations-read-verified\n":
            raise ValueError("Unexpected TEST obligations result")
        status = "denial-and-tenant-list"
        print(json.dumps({"suite": suite, "coverage": status}))
        return status
    if suite == "payment-invoice":
        if remote_probe(env, suite) != "invoice-ineligible-verified\n":
            raise ValueError("Unexpected TEST invoice result")
        status = "denial-and-ineligible"
        print(json.dumps({"suite": suite, "coverage": status}))
        return status
    if suite == "payment-lease":
        if remote_probe(env, suite) != "lease-access-verified\n":
            raise ValueError("Unexpected TEST lease result")
        status = "owner-denial-and-miss"
        print(json.dumps({"suite": suite, "coverage": status}))
        return status
    if suite == "payment-usage":
        if remote_probe(env, suite) != "usage-replay-isolated\n":
            raise ValueError("Unexpected TEST usage result")
        status = "replay-and-isolation"
        print(json.dumps({"suite": suite, "coverage": status}))
        return status
    if suite == "keycloak-health":
        keycloak_health(env)
    elif suite == "plane-health":
        plane_health(env)
    else:
        run_plane_owned_suite(suite, env, workspace)
    return "ok"


def run_selected(selected, env: dict, workspace: Path, results: dict) -> int:
    """Report the same coverage and failures in both scheduled lanes."""
    for name in selected:
        try:
            results[name] = run_suite(name, env, workspace)
        except Exception as exc:
            print(json.dumps({"suite": name, "error": str(exc), "suites": results}, sort_keys=True))
            return 1
    failed = "failed" in results.values()
    print(json.dumps({"status": "failed" if failed else "passed", "suites": results}, sort_keys=True))
    return int(failed)
