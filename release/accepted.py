"""Verify that an accepted component baseline is an actual stable release.

Development snapshots can qualify artifacts, but cannot reserve a stable version.
The GitHub API, rather than candidate-controlled provenance flags, establishes
the release channel and immutable tag target. Owner runtimes are selected by
the owner's immutable published version tag. OCI content hashes only verify
the bytes retrieved after selection.
"""
from __future__ import annotations

import json
import hashlib
import os
import re
import subprocess
import urllib.error
import urllib.request
from urllib.parse import urlparse
from pathlib import Path

from release.policy import PolicyError, json_document, load_bundle, require, version

SHA = re.compile(r"[0-9a-f]{40}\Z")
REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
OWNER_RUNTIME_REPOSITORIES = {
    "hyperme-sh/acl-service",
    "hyperme-sh/auth-service",
    "hyperme-sh/user-service",
}


def owner_runtime_reference(repository, tag):
    require(repository in OWNER_RUNTIME_REPOSITORIES, "Unexpected OCI owner repository")
    require(isinstance(tag, str) and tag.startswith("v"), "Owner runtime requires a version tag")
    version(tag[1:])
    return f"ghcr.io/{repository}/runtime:{tag}"


def verify_published_owner_tag(repository, tag, *, fetch=None):
    """Use the owning GitHub repository's stable immutable release tag as authority."""
    reference = owner_runtime_reference(repository, tag)
    fetch = fetch or github_json
    published = fetch(f"repos/{repository}/releases/tags/{tag}")
    require(published.get("tag_name") == tag, "Published release tag mismatch")
    require(published.get("prerelease") is False and published.get("draft") is False,
            "Owner runtime must be a published stable release")
    require(published.get("immutable") is True, "Owner runtime release must be immutable")
    verify_tag_ref(repository, tag, fetch)
    return reference


def verify_tag_ref(repository, tag, fetch):
    reference = fetch(f"repos/{repository}/git/ref/tags/{tag}")
    require(reference.get("ref") == "refs/tags/" + tag, "Stable tag reference mismatch")
    target = reference.get("object", {})
    seen = set()
    for _ in range(4):
        sha = target.get("sha")
        require(isinstance(sha, str) and SHA.fullmatch(sha) and sha not in seen, "Invalid stable tag target")
        seen.add(sha)
        if target.get("type") == "commit":
            return sha
        require(target.get("type") == "tag", "Unsupported stable tag target")
        target = fetch(f"repos/{repository}/git/tags/{sha}").get("object", {})
    raise PolicyError("Stable tag chain exceeds limit")


def verify_owner_runtime(reference, repository, *, run=subprocess.run):
    """Pull only the selected tag and return the local identity of its verified bytes."""
    require(isinstance(reference, str)
            and reference == owner_runtime_reference(repository, reference.rpartition(":")[2]),
            "Unexpected owner runtime version reference")
    try:
        pulled = run(["docker", "pull", reference], check=True, capture_output=True, text=True, timeout=180)
        digests = [line.removeprefix("Digest: ") for line in pulled.stdout.splitlines()
                   if line.startswith("Digest: ")]
        require(len(digests) == 1 and DIGEST.fullmatch(digests[0]), "Owner runtime tag has no unique OCI digest")
        inspected = run(["docker", "image", "inspect", "--format", "{{json .}}", reference],
                        check=True, capture_output=True, text=True, timeout=30)
        image = json.loads(inspected.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        raise PolicyError("Unable to verify the owner OCI version tag") from None
    require(isinstance(image, dict) and isinstance(image.get("RepoDigests"), list)
            and f"ghcr.io/{repository}/runtime@{digests[0]}" in image["RepoDigests"],
            "Locally inspected image differs from the selected pull")
    image_id = image.get("Id")
    require(isinstance(image_id, str) and DIGEST.fullmatch(image_id), "Owner runtime has no local image ID")
    return image_id


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def github_json(path, *, document_type=dict):
    """Read only the fixed GitHub API origin, without credential redirects."""
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GH_TOKEN", "")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request("https://api.github.com/" + path, headers=headers)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=10) as response:
            raw = response.read(1024 * 1024 + 1)
        require(len(raw) <= 1024 * 1024, "GitHub release response exceeds limit")
        value = json.loads(raw)
        require(isinstance(value, document_type), "Invalid GitHub release response")
        return value
    except (OSError, ValueError, urllib.error.HTTPError):
        raise PolicyError("Unable to verify accepted stable release with GitHub") from None


def github_asset(repository, asset_id):
    """Read a digest-bound provenance attachment; never forward API credentials."""
    require(REPOSITORY.fullmatch(repository) and type(asset_id) is int and asset_id > 0,
            "Invalid provenance asset identity")
    headers = {"Accept": "application/octet-stream", "X-GitHub-Api-Version": "2022-11-28"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    opener = urllib.request.build_opener(_NoRedirect())
    request = urllib.request.Request(f"https://api.github.com/repos/{repository}/releases/assets/{asset_id}", headers=headers)
    try:
        try:
            response = opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            location = error.headers.get("Location", "")
            code = error.code
            error.close()
            target = urlparse(location)
            require(code in {302, 303, 307} and target.scheme == "https"
                    and target.hostname == "release-assets.githubusercontent.com"
                    and target.port in {None, 443} and not target.username
                    and not target.password and not target.fragment,
                    "Untrusted provenance asset redirect")
            # The signed CDN URL is obtained from the fixed GitHub API origin.
            # It receives no API token, cookies or caller-controlled headers.
            response = opener.open(urllib.request.Request(location, headers={"Accept": "application/octet-stream"}), timeout=10)
        with response:
            raw = response.read(1024 * 1024 + 1)
        require(len(raw) <= 1024 * 1024, "Provenance attachment exceeds limit")
        return raw
    except (OSError, ValueError):
        raise PolicyError("Unable to verify published container provenance") from None


# Renamed repositories retain their release component IDs and recorded provenance.
FORMER_REPOSITORIES = {
    "hyperme-sh/ticket": "hyperme-sh/hypermesh-ticket",
    "hyperme-sh/plane": "hyperme-sh/hypermesh-plane",
    "hyperme-sh/gateway": "hyperme-sh/hypermesh-gateway",
    "hyperme-sh/orchestrator": "hyperme-sh/hypermesh-orchestrator",
}


def component_name(repository):
    return FORMER_REPOSITORIES.get(repository, repository).split("/")[1]


def verify_accepted_record(root, repository, *, required=False, fetch=None, fetch_asset=None,
                           verify_runtime=None, baseline_tag=None):
    """Verify an explicitly selected owner tag or an unrelated package/container record."""
    require(isinstance(repository, str) and REPOSITORY.fullmatch(repository), "Invalid repository identity")
    if baseline_tag is not None:
        reference = verify_published_owner_tag(repository, baseline_tag, fetch=fetch)
        (verify_runtime or verify_owner_runtime)(reference, repository)
        return baseline_tag[1:]
    root = Path(root).resolve()
    folder = root / "releases/accepted"
    manifest = folder / "release.json"
    provenance_path = folder / "provenance.json"
    if not manifest.exists() and not provenance_path.exists():
        require(not required,
                "No accepted stable release; test qualification is not a stable baseline")
        return None
    require(manifest.is_file() and provenance_path.is_file(), "Accepted stable release requires manifest and provenance")
    require(manifest.resolve().is_relative_to(root) and provenance_path.resolve().is_relative_to(root), "Accepted record escapes checkout")
    bundle = load_bundle(manifest)
    name = component_name(repository)
    require(set(bundle["components"]) == {name}, "Accepted record must contain its owning component")
    component = bundle["components"][name]
    require(not (repository in OWNER_RUNTIME_REPOSITORIES and component["artifact"]["kind"] == "container"),
            "Accepted owner runtime requires an explicit stable version tag")
    provenance = json_document(provenance_path)
    allowed_sources = {repository, FORMER_REPOSITORIES.get(repository, repository)}
    historical_repository = provenance.get("repository") if isinstance(provenance, dict) else None
    require(isinstance(historical_repository, str) and historical_repository in allowed_sources,
            "Accepted provenance repository mismatch")
    tag = "v" + component["version"]
    require(provenance.get("tag") == tag, "Accepted baseline requires a stable version tag; test snapshots are qualification only")
    revision = provenance.get("revision")
    require(isinstance(revision, str) and SHA.fullmatch(revision), "Accepted source revision must be immutable")
    release_id = provenance.get("release_id")
    require(type(release_id) is int and release_id > 0, "Accepted stable release ID required")
    fetch = fetch or github_json
    release = fetch(f"repos/{repository}/releases/{release_id}")
    require(release.get("id") == release_id and release.get("tag_name") == tag, "Published release identity mismatch")
    require(release.get("prerelease") is False and release.get("draft") is False,
            "A prerelease or draft cannot be an accepted stable baseline")
    require(release.get("immutable") is True, "Accepted stable release must be immutable")
    require(verify_tag_ref(repository, tag, fetch) == revision, "Stable tag source differs from accepted provenance")
    artifact = component["artifact"]
    assets = release.get("assets")
    expected = provenance.get("assets")
    require(isinstance(assets, list) and isinstance(expected, dict) and expected, "Published asset provenance required")
    published = {}
    published_assets = {}
    for asset in assets:
        require(isinstance(asset, dict) and isinstance(asset.get("name"), str), "Invalid published asset")
        require(asset["name"] not in published, "Duplicate published asset")
        published[asset["name"]] = asset.get("digest")
        published_assets[asset["name"]] = asset
    for asset_name, digest in expected.items():
        require(isinstance(asset_name, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", asset_name), "Invalid accepted asset name")
        require(isinstance(digest, str) and DIGEST.fullmatch(digest), "Accepted asset digest required")
        require(published.get(asset_name) == digest, "Accepted asset differs from the stable published release")
    if artifact["kind"] == "package":
        require("sha256:" + artifact["sha256"] in expected.values(), "Accepted component artifact is absent from stable asset provenance")
    else:
        # An OCI manifest digest is not the digest of an exported image tarball.
        # Bind it through a byte-verified attachment from this stable release.
        name = provenance.get("container_provenance_asset")
        require(isinstance(name, str) and name in expected and name in published_assets,
                "Stable container provenance attachment required")
        asset_id = published_assets[name].get("id")
        require(type(asset_id) is int and asset_id > 0, "Invalid container provenance asset ID")
        raw = (fetch_asset or github_asset)(repository, asset_id)
        require(isinstance(raw, bytes) and len(raw) <= 1024 * 1024
                and "sha256:" + hashlib.sha256(raw).hexdigest() == expected[name],
                "Published container provenance bytes differ from the stable asset")
        document = json.loads(raw)
        canonical = (
            isinstance(document, dict)
            and type(document.get("schema_version")) is int
            and document["schema_version"] == 1
            and document.get("repository") == historical_repository
            and document.get("revision") == revision
            and document.get("version") == component["version"]
            and document.get("artifact") == artifact
        )
        require(canonical, "Stable container provenance does not bind the accepted image")
    return component["version"]
