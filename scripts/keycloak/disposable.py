"""Start and stop a disposable Keycloak import for CI verification."""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from urllib.request import urlopen

KEYCLOAK_IMAGE = (
    "quay.io/keycloak/keycloak:26.8.3@"
    "sha256:d4b6ba7b426d96b94d4b47d631d6eaa435c86a4857785491522aec92c51bc222"
)
ADMIN_USER = "admin"
ADMIN_PASSWORD = "disposable-ci-admin-only"


class DisposableKeycloak:
    def __init__(self, realm_file: Path, *, name: str = "spanopticon-keycloak-ci"):
        self.realm_file = realm_file.resolve()
        self.name = name
        self.container_id: str | None = None
        self.base_url: str | None = None

    def start(self) -> str:
        self.stop()
        result = subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "-p",
                "127.0.0.1:0:8080",
                "--name",
                self.name,
                "-e",
                f"KEYCLOAK_ADMIN={ADMIN_USER}",
                "-e",
                f"KEYCLOAK_ADMIN_PASSWORD={ADMIN_PASSWORD}",
                "--mount",
                f"type=bind,src={self.realm_file},dst=/opt/keycloak/data/import/controlplane-realm.json,readonly",
                KEYCLOAK_IMAGE,
                "start-dev",
                "--import-realm",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        self.container_id = result.stdout.strip()
        port = subprocess.check_output(
            ["docker", "port", self.name, "8080/tcp"], text=True
        ).strip().split(":", 1)[-1]
        self.base_url = f"http://127.0.0.1:{port}"
        for _ in range(90):
            try:
                with urlopen(f"{self.base_url}/realms/controlplane", timeout=2) as response:
                    if response.status == 200:
                        return self.base_url
            except OSError:
                time.sleep(2)
        raise RuntimeError("Keycloak readiness timed out")

    def stop(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)
        self.container_id = None
        self.base_url = None

    def admin_env(self) -> dict:
        if not self.base_url:
            raise RuntimeError("Keycloak not started")
        return {
            "KC_BOOTSTRAP_ADMIN_USERNAME": ADMIN_USER,
            "KC_BOOTSTRAP_ADMIN_PASSWORD": ADMIN_PASSWORD,
            "KEYCLOAK_ADMIN": ADMIN_USER,
            "KEYCLOAK_ADMIN_PASSWORD": ADMIN_PASSWORD,
            "KC_HTTP_RELATIVE_PATH": "/",
            "KEYCLOAK_INTERNAL_URL": self.base_url,
        }


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "stop"))
    parser.add_argument("--realm", type=Path, required=True)
    args = parser.parse_args()
    runtime = DisposableKeycloak(args.realm)
    if args.action == "start":
        base = runtime.start()
        print(json.dumps({"base_url": base}, sort_keys=True))
    else:
        runtime.stop()


if __name__ == "__main__":
    main()