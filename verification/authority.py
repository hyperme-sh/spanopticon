"""Operator-held verification secret and durable subject erasure markers."""
import fcntl
import json
import os
from pathlib import Path
import re
import stat
from uuid import uuid4


def decode(data):
    if len(data) == 32:  # Original secret format, before the first erasure.
        return data, frozenset()
    record = json.loads(data)
    if set(record) != {"version", "key", "retired"} or record["version"] != 1:
        raise ValueError("Invalid verification authority")
    if not re.fullmatch("[0-9a-f]{64}", record["key"]):
        raise ValueError("Invalid verification key")
    scopes = record["retired"]
    if not isinstance(scopes, list) or not all(re.fullmatch("[0-9a-f]{64}", s) for s in scopes):
        raise ValueError("Invalid verification erasure markers")
    return bytes.fromhex(record["key"]), frozenset(scopes)


def read_descriptor(descriptor):
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Expected a regular verification authority file")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            return decode(stream.read()), info
    finally:
        os.close(descriptor)


def read(path):
    # A read-only projected secret can be a symlink managed by Kubernetes.
    value, _ = read_descriptor(os.open(path, os.O_RDONLY | os.O_NONBLOCK))
    return value


def replace_authority(directory, name, info, value):
    staged = ".authority-" + uuid4().hex
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream)
            stream.flush()
            # Mounted secrets can be read by a different service UID.
            os.fchown(stream.fileno(), info.st_uid, info.st_gid)
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode) & 0o777)
            os.fsync(stream.fileno())
        os.replace(staged, name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(staged, dir_fd=directory)
        except FileNotFoundError:
            pass


def record(path, scope):
    if not isinstance(scope, str) or not re.fullmatch("[0-9a-f]{64}", scope):
        raise ValueError("Invalid verification erasure marker")
    path = Path(path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parent = os.fstat(directory)
        if parent.st_uid != os.geteuid() or parent.st_mode & 0o077:
            raise ValueError("Expected an owner-only verification authority directory")
        flags = os.O_NOFOLLOW | os.O_NONBLOCK
        lock = os.open(path.name + ".lock", os.O_CREAT | os.O_RDWR | flags, 0o600, dir_fd=directory)
        try:
            locked = os.fstat(lock)
            if not stat.S_ISREG(locked.st_mode) or locked.st_uid != os.geteuid() or locked.st_nlink != 1:
                raise ValueError("Expected a private verification authority lock")
            fcntl.flock(lock, fcntl.LOCK_EX)
            (key, scopes), info = read_descriptor(os.open(path.name, os.O_RDONLY | flags, dir_fd=directory))
            if scope not in scopes:
                value = {"version": 1, "key": key.hex(), "retired": sorted(scopes | {scope})}
                replace_authority(directory, path.name, info, value)
        finally:
            os.close(lock)
    finally:
        os.close(directory)
