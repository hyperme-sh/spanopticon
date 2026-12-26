"""Run docker compose health probes on the stacks TEST plane VM over SSH."""
from __future__ import annotations

import json
import re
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


def _remote_output(env: dict, command: str) -> str:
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
        ssh.extend([target, command])
        return subprocess.check_output(ssh, text=True, timeout=120)
    finally:
        key_path.unlink(missing_ok=True)


def remote_compose_ps(env: dict) -> str:
    return _remote_output(env, compose_ps_remote_command())


def coturn_images(rows: str) -> list[str]:
    """Return only running relay image references, never the full host inventory."""
    images = []
    for line in rows.splitlines():
        name, image = line.split("\t", 1)
        if "coturn" in name.lower() or "coturn" in image.lower():
            images.append(image)
    return sorted(images)


def report_coturn(env: dict) -> None:
    rows = _remote_output(env, "docker ps --format '{{.Names}}\t{{.Image}}'")
    host = _remote_output(
        env,
        "if systemctl is-active --quiet coturn.service; then "
        "dpkg-query -W -f='${Version}' coturn || echo untracked; "
        "elif systemctl show -p ActiveState coturn.service >/dev/null; then "
        "echo inactive; else echo unknown; fi",
    ).strip()
    print(json.dumps({
        "running_coturn_images": coturn_images(rows),
        "coturn_host_service_package": host or "unknown",
    }), flush=True)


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
    report_coturn(env)
    parse_compose_ps(remote_compose_ps(env))
