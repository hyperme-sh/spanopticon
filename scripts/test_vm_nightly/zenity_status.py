"""Answer only the Visor status dialog in the nightly job's private session."""
import os
from pathlib import Path
import re
import sys
import time


def matching_process(pid, activity, host):
    proc = Path("/proc") / str(pid)
    try:
        if (proc / "exe").resolve(strict=True) != Path("/usr/bin/zenity"):
            return False
        text = f"Share status of Squad activity {activity} with test.s3r.ch?"
        args = (proc / "cmdline").read_bytes().decode().split("\0")
        if args != ["/usr/bin/zenity", "--question", "--default-cancel",
                    "--timeout=7", "--text", text, ""]:
            return False
        env = (proc / "environ").read_bytes().split(b"\0")
        if not all(f"{key}={os.environ[key]}".encode() in env
                   for key in ("DISPLAY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")):
            return False
        parent = Path("/proc") / (proc / "stat").read_text().rsplit(")", 1)[1].split()[1]
        command = (parent / "cmdline").read_bytes().decode().split("\0")
        return (command[-3] == host and
                re.fullmatch(r"chrome-extension://[a-p]{32}/", command[-2]))
    except (OSError, UnicodeError, IndexError):
        return False


def approve(activity, host):
    import pyatspi as at
    if not re.fullmatch("[a-f0-9]{12}", activity) or not Path(host).is_absolute():
        return False
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        for app in at.Registry.getDesktop(0):
            pid = app.get_process_id()
            if not matching_process(pid, activity, host):
                continue
            buttons = at.findAllDescendants(
                app, lambda node: node.getRole() == at.ROLE_PUSH_BUTTON
                and node.name in ("Yes", "OK") and node.getState().contains(at.STATE_SHOWING))
            if len(buttons) == 1 and matching_process(pid, activity, host):
                return buttons[0].queryAction().doAction(0)
        time.sleep(0.05)
    return False


if __name__ == "__main__":
    sys.exit(0 if approve(*sys.argv[1:]) else 1)
