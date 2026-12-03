"""Expire finalized local verification archives by their UTC snapshot time."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import stat

ARCHIVE = re.compile(r"verification-(\d{8}T\d{6}Z)-([0-9a-f]{32})\.tar")


@contextmanager
def open_archive_directory(directory):
    selected = Path(directory).absolute()
    expected = selected.lstat()
    if not stat.S_ISDIR(expected.st_mode) or selected.resolve(strict=True) != selected:
        raise ValueError("Expected a real archive directory path")
    fd = os.open(selected, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not os.path.samestat(expected, info) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("Expected an owner-only archive directory")
        yield fd
    finally:
        os.close(fd)


def expire(directory, days, *, apply=False, now=None):
    if days < 1:
        raise ValueError("Retention must be at least one day")
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    count = 0
    with open_archive_directory(directory) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX if apply else fcntl.LOCK_SH)
        for name in os.listdir(fd):
            match = ARCHIVE.fullmatch(name)
            if not match or not stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                continue
            try:
                captured = datetime.strptime(match[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                continue  # An impossible date cannot establish an archive age.
            if captured <= cutoff:
                count += 1
                if apply:
                    os.unlink(name, dir_fd=fd)
        if apply:
            os.fsync(fd)
    return {"eligible_archives": count, "applied": apply}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retention-days", required=True, type=int)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    directory = os.environ.get("VERIFICATION_ARCHIVE_DIRECTORY")
    if not directory:
        parser.error("Set VERIFICATION_ARCHIVE_DIRECTORY to the private archive directory")
    print(json.dumps(expire(Path(directory), args.retention_days, apply=args.apply)))


if __name__ == "__main__":
    main()
