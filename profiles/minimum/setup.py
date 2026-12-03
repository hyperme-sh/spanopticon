"""Create private, fresh local issuer configuration in a new directory."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from uuid import uuid4

from examples.operator.passwords import hash_password
from .config_files import config_directory, read_config


def setup(root):
    root.mkdir(mode=0o700)
    subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", "issuer.key"], cwd=root, check=True)
    subprocess.run(["openssl", "pkey", "-in", "issuer.key", "-pubout", "-out", "issuer.pub"], cwd=root, check=True)
    accounts = {}
    clients = {}
    for name in ("owner", "other"):
        password = secrets.token_urlsafe(32)
        tenant = str(uuid4())
        clients[name] = {"password": password, "tenant_id": tenant}
        accounts[name] = {"subject": str(uuid4()), "tenant_id": tenant,
                          "password_hash": hash_password(password)}
    (root / "accounts.json").write_text(json.dumps(accounts))
    (root / "clients.json").write_text(json.dumps(clients))
    (root / "compose.env").write_text(f"MINIMUM_CONFIG={root.resolve()}\nMINIMUM_TENANT={clients['owner']['tenant_id']}\n"
                                      f"MINIMUM_POSTGRES_PASSWORD={secrets.token_hex(24)}\n")
    (root / "compose.env").chmod(0o600)
    (root / "clients.json").chmod(0o600)
    for name in ("issuer.key", "issuer.pub", "accounts.json"):
        (root / name).chmod(0o444)  # Individual read-only mounts inside a mode-0700 parent.


def upgrade_password_hashes(root):
    accounts, mode = read_config(root, 'accounts.json')
    clients, _ = read_config(root, 'clients.json')
    if accounts.keys() != clients.keys():
        raise ValueError('Client credentials differ from the configured accounts')
    for name, account in accounts.items():
        client = clients[name]
        if account['tenant_id'] != client['tenant_id']:
            raise ValueError('Client tenant differs from the configured account')
        account['password_hash'] = hash_password(client['password'])
    with tempfile.NamedTemporaryFile(mode='w', prefix='.accounts-', dir=root, delete=False) as target:
        staged = Path(target.name)
        try:
            json.dump(accounts, target)
            target.flush()
            # Keep the access used by existing read-only mounts without adding permissions.
            os.fchmod(target.fileno(), mode & 0o444)
            os.fsync(target.fileno())
            staged.replace(root / 'accounts.json')
        finally:
            staged.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', nargs='?', type=Path, help='Confirm MINIMUM_CONFIG')
    parser.add_argument('--upgrade-password-hashes', action='store_true')
    args = parser.parse_args(argv)
    try:
        root = config_directory()
        if args.directory is not None and args.directory.absolute() != root:
            raise ValueError('Use the directory configured by MINIMUM_CONFIG')
        if args.upgrade_password_hashes:
            upgrade_password_hashes(root)
        else:
            setup(root)
    except (KeyError, OSError, TypeError, ValueError, subprocess.CalledProcessError):
        parser.error('Check that MINIMUM_CONFIG and the issuer configuration are valid')


if __name__ == "__main__":
    main()
