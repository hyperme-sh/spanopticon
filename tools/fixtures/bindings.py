"""Dry startup configuration validation; no person or grant provisioning."""

import argparse
import json
import os
from pathlib import Path
import sys
import stat

from startup_contract import (
    InvalidBinding,
    MAX_BYTES,
    ORGANIZATIONS,
    canonical_binding as validate,
    read_private,
    validate as validate_deployment,
    load as load_deployment,
)

CONFIG_PATH = "/run/secrets/spanopticon-startup-identity.json"


class PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise InvalidBinding()


def load(path):
    return validate(read_private(path))


def deployment_bytes(value):
    return (
        json.dumps(validate_deployment(value), sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode()


def load_deployment_bytes(path):
    return deployment_bytes(load_deployment(path))


def reference_environment():
    # Render references only, never identifiers, configuration bytes or credentials.
    return "STARTUP_IDENTITY_CONFIG_FILE=" + CONFIG_PATH + "\n"


def prepare_user_mount(source, directory):
    """Stage an owner-only file and return an inactive User Compose fragment."""
    raw = load_deployment_bytes(source)
    if (
        not directory.is_absolute()
        or directory != directory.resolve()
        or "$" in str(directory)
    ):
        raise InvalidBinding()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        with_directory = os.open(directory, flags)
        try:
            info = os.fstat(with_directory)
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                raise InvalidBinding()
            name = "spanopticon-startup-identity.json"
            fd = os.open(
                name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=with_directory,
            )
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
            except OSError:
                os.unlink(name, dir_fd=with_directory)
                raise
        finally:
            os.close(with_directory)
    except OSError:
        raise InvalidBinding() from None
    return {
        "services": {
            "user-service": {
                "environment": {
                    "STARTUP_IDENTITY_ENABLED": "0",
                    "STARTUP_IDENTITY_CONFIG_FILE": CONFIG_PATH,
                },
                "volumes": [
                    {
                        "type": "bind",
                        "source": str(directory / name),
                        "target": CONFIG_PATH,
                        "read_only": True,
                        "bind": {"create_host_path": False},
                    }
                ],
            }
        }
    }


def main(argv=None):
    parser = PrivateArgumentParser(description=__doc__)
    parser.add_argument(
        "operation",
        choices=("validate", "validate-deployment", "reference", "prepare-user-mount"),
    )
    parser.add_argument("--file", type=Path)
    parser.add_argument("--directory", type=Path)
    try:
        args = parser.parse_args(argv)
        if args.operation == "prepare-user-mount":
            if args.file is None or args.directory is None:
                raise InvalidBinding()
            print(json.dumps(prepare_user_mount(args.file, args.directory)))
            return 0
        if args.directory is not None:
            raise InvalidBinding()
        if args.operation == "reference":
            if args.file is not None:
                raise InvalidBinding()
            print(reference_environment(), end="")
        else:
            if args.file is None:
                raise InvalidBinding()
            if args.operation == "validate-deployment":
                load_deployment(args.file)
            else:
                load(args.file)
            print('{"valid":true,"version":1}')
        return 0
    except InvalidBinding:
        print("Startup identity configuration refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
