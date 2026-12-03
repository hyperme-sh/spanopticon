"""Select and write a local sample report without replacing existing files."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path

from deployment.artifact_files import open_directory


def output_path(argv, description, setting, default):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--output', type=Path, help=f'Confirm {setting}')
    args = parser.parse_args(argv)
    output = Path(os.environ.get(setting, default)).absolute()
    if args.output is not None and args.output.absolute() != output:
        parser.error(f'Output must match {setting}')
    return output


@contextmanager
def output_directory(output):
    parent = output.parent
    if parent.resolve() != parent:
        raise ValueError('Sample output must use a real directory path')
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    expected = parent.lstat()
    with open_directory(parent) as directory:
        if not os.path.samestat(expected, os.fstat(directory)):
            raise ValueError('Sample output directory changed')
        try:
            os.stat(output.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            yield directory
        else:
            raise FileExistsError(output)
