"""Private configuration for the minimum local issuer tools."""

import json
import os
from pathlib import Path
import stat


def config_directory():
    path = Path(os.environ['MINIMUM_CONFIG']).absolute()
    if path.resolve() != path:
        raise ValueError('MINIMUM_CONFIG must use a real directory path')
    return path


def read_config(directory, name):
    flags = os.O_RDONLY | os.O_NOFOLLOW
    parent = os.open(directory, flags | os.O_DIRECTORY)
    try:
        info = os.fstat(parent)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError('Expected a private configuration directory')
        fd = os.open(name, flags | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, 'rb') as source:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid():
                raise ValueError('Expected a regular owned configuration file')
            content = source.read(65537)
            if len(content) > 65536:
                raise ValueError('Configuration exceeds its size limit')
            return json.loads(content), stat.S_IMODE(info.st_mode)
    finally:
        os.close(parent)
