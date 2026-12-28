"""Pass one grant to Visor through a pipe and close it on parent EOF."""
import signal
import subprocess
import sys


class SessionInterrupted(Exception):
    """The parent cancelled or the startup deadline expired."""


def interrupt_session(*_):
    raise SessionInterrupted


def shutdown(host):
    host.stdin.close()
    try:
        return host.wait(timeout=10)
    except subprocess.TimeoutExpired:
        host.kill()
        host.wait()
        return 1


def serve(host, line):
    # The Linux desktop runner waits 15 seconds for this handshake. Cover
    # blocked writes and partial readiness lines under the same deadline.
    try:
        signal.signal(signal.SIGTERM, interrupt_session)
        signal.signal(signal.SIGALRM, interrupt_session)
        signal.alarm(10)
        host.stdin.write(line)
        host.stdin.flush()
        if host.stdout.readline(7) != b"ready\n":
            raise SessionInterrupted
        signal.alarm(0)
        print("ready", flush=True)
        sys.stdin.buffer.read(1)
    except (SessionInterrupted, OSError):
        signal.alarm(0)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        host.kill()
        host.wait()
        return 1
    # A second termination request must not interrupt bounded cleanup.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    return shutdown(host)


def main():
    line = sys.stdin.buffer.readline(32769)
    if not line.endswith(b"\n") or len(line) > 32768:
        return 1
    with subprocess.Popen(["/opt/spanopticon/test-journeys/owner.py", "serve"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as host:
        return serve(host, line)


if __name__ == "__main__":
    sys.exit(main())
