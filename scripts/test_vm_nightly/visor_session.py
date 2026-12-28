"""Pass one grant to Visor through a FIFO and close it on parent EOF."""
import subprocess
import sys


def shutdown(host):
    host.stdin.close()
    try:
        return host.wait(timeout=10)
    except subprocess.TimeoutExpired:
        host.kill()
        host.wait()
        return 1


def main():
    line = sys.stdin.buffer.readline(32769)
    if not line.endswith(b"\n") or len(line) > 32768:
        return 1
    with subprocess.Popen(["/opt/spanopticon/test-journeys/owner.py", "serve"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as host:
        try:
            host.stdin.write(line)
            host.stdin.flush()
            if host.stdout.readline(7) != b"ready\n":
                return 1
            print("ready", flush=True)
            sys.stdin.buffer.read(1)
        finally:
            status = shutdown(host)
        return status


if __name__ == "__main__":
    sys.exit(main())
