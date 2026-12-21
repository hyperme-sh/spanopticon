"""Run docker compose health probes on the stacks TEST plane VM over SSH."""
from __future__ import annotations

import os
import stat
import subprocess
import tempfile
from pathlib import Path

from scripts.test_vm_nightly.targets import COMPOSE_PROJECT


def _write_key(raw: str) -> Path:
    handle = tempfile.NamedTemporaryFile(prefix="test-vm-ssh-", delete=False)
    handle.write(raw.encode() if raw.endswith("\n") else (raw + "\n").encode())
    handle.flush()
    path = Path(handle.name)
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return path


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
        ssh.extend([
            target,
            f"docker compose -p {COMPOSE_PROJECT} ps --format '{{{{.Name}}}}\\t{{{{.Status}}}}'",
        ])
        return subprocess.check_output(ssh, text=True, timeout=120)
    finally:
        key_path.unlink(missing_ok=True)


def assert_plane_services_running(env: dict) -> None:
    output = remote_compose_ps(env)
    if not output.strip():
        raise ValueError(f"compose project {COMPOSE_PROJECT} reported no services")
    unhealthy = [
        line for line in output.splitlines()
        if "running" not in line.lower() and "healthy" not in line.lower()
    ]
    if unhealthy and len(unhealthy) == len(output.splitlines()):
        raise ValueError("plane-test compose services are not running")