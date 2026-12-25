"""Run docker compose health probes on the stacks TEST plane VM over SSH."""
from __future__ import annotations

import re
import shlex
import stat
import subprocess
import tempfile
from pathlib import Path

from scripts.test_vm_nightly.targets import COMPOSE_PROJECT

_UNHEALTHY = re.compile(r"\b(unhealthy|exited|dead|restarting)\b", re.IGNORECASE)


def compose_ps_remote_command() -> str:
    return (
        f"docker compose -p {COMPOSE_PROJECT} ps --all "
        "--format '{{.Name}}\\t{{.Status}}'"
    )


def _write_key(raw: str) -> Path:
    handle = tempfile.NamedTemporaryFile(prefix="test-vm-ssh-", delete=False)
    handle.write(raw.encode() if raw.endswith("\n") else (raw + "\n").encode())
    handle.flush()
    path = Path(handle.name)
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return path


def budget_check_command() -> str:
    # Payment performs the authenticated Plane request. No service secret leaves the container.
    probe = (
        "import http.client; "
        "c=http.client.HTTPConnection('127.0.0.1',8000,timeout=10); "
        "c.request('GET','/api/v1/health/budgets'); "
        "r=c.getresponse(); "
        "raise SystemExit(0 if r.status==204 and not r.read(1) else 1)"
    )
    return (f"docker compose -p {COMPOSE_PROJECT} exec -T payment "
            f"/app/.venv/bin/python -c {shlex.quote(probe)}")


def remote_compose_ps(env: dict) -> str:
    target = env["STACKS_TEST_SSH_TARGET"].strip()
    key_path = _write_key(env["TEST_SSH_KEY"])
    jump = (env.get("STACKS_TEST_JUMP_HOST") or "").strip()
    try:
        ssh = [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-i",
            str(key_path),
        ]
        if jump:
            ssh.extend(["-J", jump])
        ssh.extend([target, compose_ps_remote_command() + " && " + budget_check_command()])
        return subprocess.check_output(ssh, text=True, timeout=120)
    finally:
        key_path.unlink(missing_ok=True)


def parse_compose_ps(output: str) -> None:
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"compose project {COMPOSE_PROJECT} reported no services")
    for line in lines:
        _name, separator, status = line.partition("\t")
        if not separator or not status.strip():
            raise ValueError(f"compose status line refused: {line}")
        status_lower = status.strip().lower()
        if _UNHEALTHY.search(status_lower):
            raise ValueError(f"compose service unhealthy: {line}")
        if not (status_lower.startswith("up") or "running" in status_lower):
            raise ValueError(f"compose service unhealthy: {line}")


def assert_plane_services_running(env: dict) -> None:
    parse_compose_ps(remote_compose_ps(env))