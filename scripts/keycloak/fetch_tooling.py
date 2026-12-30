"""Fetch pinned hyperme-sh/controlplane-keycloak sources into a workspace directory."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tarfile
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

_GIT_SHA = re.compile(r"^[a-f0-9]{40}$")
_REPO = re.compile(r"^hyperme-sh/controlplane-keycloak$")

ROOT = Path(__file__).resolve().parents[2]
PIN = ROOT / "keycloak" / "tooling_source.json"


def load_pin() -> dict:
    return json.loads(PIN.read_text())


def release_revision(pin):
    """Resolve the published OCI tag and verify its source before downloading tooling."""
    tag = pin["tag"]
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Keycloak release required")
    image = "hyperme-sh/controlplane-keycloak"
    with urlopen(f"https://ghcr.io/token?service=ghcr.io&scope=repository:{image}:pull", timeout=30) as response:
        access = json.load(response)["token"]

    def document(path):
        request = Request(f"https://ghcr.io/v2/{image}/{path}")
        request.add_unredirected_header("Authorization", "Bearer " + access)
        request.add_header("Accept", "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json")
        with urlopen(request, timeout=30) as response:
            return json.load(response)

    digest = document("manifests/" + tag)["config"]["digest"]
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Invalid Keycloak image metadata")
    revision = document("blobs/" + digest)["config"]["Labels"]["org.opencontainers.image.revision"]
    if revision != pin["revision"] or not _GIT_SHA.fullmatch(revision):
        raise ValueError("Keycloak release source mismatch")
    return revision


def fetch(token: str | None, output: Path) -> Path:
    pin = load_pin()
    output = output.resolve()
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True, mode=0o700)
    repo = pin["repository"]
    revision = release_revision(pin)
    if not _REPO.fullmatch(repo) or not _GIT_SHA.fullmatch(revision):
        raise ValueError("pinned controlplane-keycloak source refused")
    owner, name = repo.split("/", 1)
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/repos/{owner}/{name}/tarball/{revision}"
    request = Request(url, headers=headers, method="GET")
    with urlopen(request, timeout=120) as response:
        payload = response.read()
    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as archive:
        archive.write(payload)
        archive_path = Path(archive.name)
    try:
        with tarfile.open(archive_path, "r:gz") as tar:
            members = []
            for member in tar.getmembers():
                if member.name.startswith("/") or ".." in Path(member.name).parts:
                    raise ValueError("archive member path refused")
                if member.isfile() or member.isdir():
                    members.append(member)
            top_levels = {member.name.split("/", 1)[0] for member in members if member.name}
            if len(top_levels) != 1:
                raise ValueError("Unexpected archive layout")
            tar.extractall(output, members=members, filter="data")
            extracted = output / top_levels.pop()
            keycloak_dir = extracted / "keycloak"
            if not keycloak_dir.is_dir():
                raise ValueError("controlplane-keycloak layout refused")
            target = output / "keycloak"
            shutil.move(str(keycloak_dir), str(target))
            shutil.rmtree(extracted, ignore_errors=True)
    finally:
        archive_path.unlink(missing_ok=True)
    realm = target / Path(pin["realm_import"]).relative_to("keycloak")
    if not realm.is_file():
        raise ValueError("realm import missing from pinned revision")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    path = fetch(token, args.output)
    print(json.dumps({"keycloak_tooling": str(path)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())