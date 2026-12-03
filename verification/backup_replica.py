"""Stream a verification archive to or from a private replica directory over SSH."""
import argparse
from datetime import datetime
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import sys
from uuid import UUID, uuid4

from .backup_expiry import ARCHIVE, open_archive_directory


def archive_name(captured: datetime, snapshot: UUID):
    stamp = captured.isoformat(timespec="seconds").replace("-", "").replace(":", "")
    return f"verification-{stamp}Z-{snapshot.hex}.tar"


def upload_archive(fd, captured, snapshot, digest, stream):
    staged = ".verification-upload-" + uuid4().hex
    descriptor = os.open(staged, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600, dir_fd=fd)
    try:
        with os.fdopen(descriptor, "w+b") as archive:
            shutil.copyfileobj(stream, archive)
            archive.seek(0)
            if hashlib.file_digest(archive, "sha256").hexdigest() != digest:
                raise ValueError("Archive digest mismatch")
            os.fsync(archive.fileno())
        os.link(staged, archive_name(captured, snapshot), src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    finally:
        os.unlink(staged, dir_fd=fd)
    os.fsync(fd)


def download_archive(fd, captured, snapshot, digest, stream):
    descriptor = os.open(archive_name(captured, snapshot), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError("Expected a regular replica archive")
        with os.fdopen(descriptor, "rb", closefd=False) as archive:
            if hashlib.file_digest(archive, "sha256").hexdigest() != digest:
                raise ValueError("Archive digest mismatch")
            archive.seek(0)
            shutil.copyfileobj(archive, stream)
    finally:
        os.close(descriptor)


def transfer(directory, name, digest, *, upload, stream):
    match = ARCHIVE.fullmatch(name)
    if not match or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Expected a finalized archive name and SHA-256 digest")
    captured = datetime.strptime(match[1], "%Y%m%dT%H%M%SZ")
    snapshot = UUID(hex=match[2])
    with open_archive_directory(directory) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX if upload else fcntl.LOCK_SH)
        if upload:
            upload_archive(fd, captured, snapshot, digest, stream)
        else:
            download_archive(fd, captured, snapshot, digest, stream)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["put", "get"])
    parser.add_argument("directory", nargs="?", type=Path, help="Confirm the configured archive directory")
    parser.add_argument("name")
    parser.add_argument("sha256")
    args = parser.parse_args(argv)
    directory = Path(os.environ.get("VERIFICATION_ARCHIVE_DIRECTORY", "archives")).absolute()
    if args.directory is not None and args.directory.absolute() != directory:
        parser.error("Use the configured VERIFICATION_ARCHIVE_DIRECTORY")
    upload = args.operation == "put"
    transfer(directory, args.name, args.sha256, upload=upload,
             stream=sys.stdin.buffer if upload else sys.stdout.buffer)


if __name__ == "__main__":
    main()
