"""Exercise the public SDK with two independently issued tenant tokens."""
import argparse
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from .client import get_tenant
from .config_files import config_directory, read_config


def check(api, issuer, accounts):
    tenant = accounts["owner"]["tenant_id"]
    for name in ("owner", "other"):
        body = json.dumps({"username": name, "password": accounts[name]["password"]}).encode()
        request = Request(issuer + "/token", data=body, headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=10) as response:
            token = json.load(response)["access_token"]
        if name == "owner":
            assert get_tenant(api, tenant, token) == {"tenant_id": tenant}
        else:
            try:
                get_tenant(api, tenant, token)
            except HTTPError as error:
                if error.code != 403:
                    raise
            else:
                raise RuntimeError("Second tenant was granted access")


def main(argv=None):
    parser = argparse.ArgumentParser()
    for name in ("api", "issuer"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument('--accounts', type=Path, help='Confirm clients.json under MINIMUM_CONFIG')
    args = parser.parse_args(argv)
    try:
        directory = config_directory()
        if args.accounts is not None and args.accounts.absolute() != directory / 'clients.json':
            raise ValueError('Use clients.json under MINIMUM_CONFIG')
        accounts, _ = read_config(directory, 'clients.json')
    except (KeyError, OSError, ValueError):
        parser.error('Check MINIMUM_CONFIG and its private clients.json file')
    else:
        check(args.api, args.issuer, accounts)


if __name__ == "__main__":
    main()
