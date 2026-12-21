"""Import controlplane realm and apply broker/client configure (idempotent)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run_configure(tooling: Path, env: dict) -> int:
    script = tooling / "configure_idp_brokers.py"
    if not script.is_file():
        raise ValueError("configure_idp_brokers.py missing from tooling")
    merged = {**os.environ, **env, "PYTHONPATH": str(tooling)}
    return subprocess.run([sys.executable, str(script)], env=merged, check=False).returncode


def bootstrap(tooling: Path, admin_env: dict, *, repeats: int = 1) -> None:
    failures = 0
    for attempt in range(repeats):
        code = run_configure(tooling, admin_env)
        if code != 0:
            failures += 1
            print(json.dumps({"configure_attempt": attempt + 1, "exit_code": code}, sort_keys=True))
    if failures:
        raise SystemExit(1)


def _env_nonempty(environment: dict, *names: str) -> str:
    for name in names:
        value = (environment.get(name) or "").strip()
        if value:
            return value
    return ""


def live_reconcile_admin_env(target: str, environment: dict | None = None) -> dict:
    if target not in ("test", "prod"):
        raise ValueError("target must be test or prod")
    env = os.environ if environment is None else environment
    prefix = "KC_TEST_" if target == "test" else "KC_PROD_"
    base = _env_nonempty(env, prefix + "KEYCLOAK_URL", "KEYCLOAK_INTERNAL_URL")
    user = _env_nonempty(
        env,
        prefix + "BOOTSTRAP_ADMIN_USERNAME",
        "KC_BOOTSTRAP_ADMIN_USERNAME",
    )
    password = _env_nonempty(
        env,
        prefix + "BOOTSTRAP_ADMIN_PASSWORD",
        "KC_BOOTSTRAP_ADMIN_PASSWORD",
    )
    if not base or not user or not password:
        raise ValueError(f"live reconcile requires {prefix}* or KC_BOOTSTRAP_* credentials")
    return {
        "KEYCLOAK_INTERNAL_URL": base,
        "KC_BOOTSTRAP_ADMIN_USERNAME": user,
        "KC_BOOTSTRAP_ADMIN_PASSWORD": password,
    }


def live_reconcile(target: str, tooling: Path) -> None:
    bootstrap(tooling, live_reconcile_admin_env(target), repeats=2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tooling", type=Path, required=True)
    parser.add_argument("--mode", choices=("ci-verify", "live-reconcile"), required=True)
    parser.add_argument("--target", choices=("test", "prod"))
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    tooling = args.tooling.resolve()
    if args.mode == "live-reconcile":
        if os.environ.get("GITHUB_REPOSITORY") != "hyperme-sh/spanopticon":
            raise SystemExit("fork refused")
        live_reconcile(args.target or "test", tooling)
        return 0
    admin_env = json.loads(os.environ.get("KEYCLOAK_ADMIN_ENV", "{}"))
    bootstrap(tooling, admin_env, repeats=max(1, args.repeats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())