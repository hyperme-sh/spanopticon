"""Read regular artifacts and write new files relative to open directories."""

from contextlib import contextmanager
import os
from pathlib import Path
import stat


@contextmanager
def open_directory(path, *, dir_fd=None):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


@contextmanager
def new_output(path):
    path = Path(path)
    name = filename(path.name)
    with open_directory(path.parent.resolve(strict=True)) as parent:
        os.mkdir(name, mode=0o700, dir_fd=parent)
        with open_directory(name, dir_fd=parent) as directory:
            info = os.fstat(directory)
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError('Expected a private artifact output directory')
            yield directory


@contextmanager
def blob_directory(layout, *, create=False):
    if create:
        os.mkdir('blobs', mode=0o700, dir_fd=layout)
    with open_directory('blobs', dir_fd=layout) as blobs:
        if create:
            os.mkdir('sha256', mode=0o700, dir_fd=blobs)
        with open_directory('sha256', dir_fd=blobs) as sha256:
            yield sha256


def filename(name):
    if Path(name).name != name or name in ('', '.', '..'):
        raise ValueError('Expected a single artifact filename')
    return name


@contextmanager
def open_regular(path, *, dir_fd=None):
    if dir_fd is not None:
        path = filename(path)
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=dir_fd)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError('Expected a regular artifact file')
        with os.fdopen(descriptor, 'rb', closefd=False) as stream:
            yield stream
    finally:
        os.close(descriptor)


def write_new(directory, name, data, *, mode=0o600):
    descriptor = os.open(filename(name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode, dir_fd=directory)
    with os.fdopen(descriptor, 'wb') as stream:
        stream.write(data)
