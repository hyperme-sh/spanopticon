"""Admit a qualified owner OCI patch against the most recent immutable stable API.

The caller supplies the approved prior tag, source revision and whole-image
digest from trusted owner state, independent of the candidate checkout and
the registry's current tag lookup. Select by version tag and verify each
image's digest before reading its API. A missing approved prior binding
stops admission; a release asset or a digest observed from the pull is not
an approved prior binding.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release.accepted import owner_runtime_reference, verify_owner_runtime
from release.policy import PolicyError, compatible, require, version


OWNERS = {
    "hyperme-sh/acl-service": "acl_service",
    "hyperme-sh/auth-service": "auth_service",
    "hyperme-sh/user-service": "user_service",
}
DIGEST = re.compile(r"sha256:[a-f0-9]{64}\Z")
SHA = re.compile(r"[a-f0-9]{40}\Z")


def github(path):
    return json.loads(subprocess.check_output(["gh", "api", path], timeout=40))


def previous_release(repository, target, fetch=github):
    wanted = version(target.removeprefix("v"))
    matches = []
    for page in range(1, 101):
        releases = fetch(f"repos/{repository}/releases?per_page=100&page={page}")
        require(isinstance(releases, list) and len(releases) <= 100, "Incomplete release inventory")
        for release in releases:
            if release.get("prerelease") is not False or release.get("draft") is not False:
                continue
            tag = release.get("tag_name", "")
            if not re.fullmatch(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", tag):
                continue
            number = version(tag[1:])
            if number[:2] == wanted[:2] and number != wanted:
                matches.append((number, release))
        if len(releases) < 100:
            break
    else:
        raise PolicyError("Release inventory exceeds the verification limit")
    require(matches, "A prior stable release on the same line is required")
    number, latest = max(matches, key=lambda item: item[0])
    require(number[2] < wanted[2], "Patch is older than the current stable release")
    require(latest.get("immutable") is True, "Prior stable release must be immutable")
    return latest


def baseline_image(repository, tag, *, fetch=github):
    release = previous_release(repository, tag, fetch)
    previous = release["tag_name"]
    source = fetch(f"repos/{repository}/commits/{previous}")["sha"]
    require(isinstance(source, str) and SHA.fullmatch(source), "Missing stable tag revision")
    return owner_runtime_reference(repository, previous), source


def openapi(image, repository, revision, *, expected_digest, run=subprocess.run):
    verify_owner_runtime(image, repository, revision, expected_digest, run=run)
    code = f"import json; from {OWNERS[repository]}.app import app; print(json.dumps(app.openapi()))"
    exported = run(["docker", "run", "--rm", "--pull=never", "--network", "none", "--read-only",
                    "--tmpfs", "/tmp:rw,nosuid,nodev,size=32m", "--cap-drop", "ALL",
                    "--security-opt", "no-new-privileges", "--entrypoint", "python",
                    image, "-I", "-B", "-c", code], check=True, capture_output=True, text=True, timeout=60)
    require(len(exported.stdout) <= 4 * 1024 * 1024, "Runtime API document is oversized")
    return json.loads(exported.stdout)


def compare(previous, candidate):
    for document in (previous, candidate):
        require(isinstance(document, dict) and isinstance(document.get("openapi"), str)
                and isinstance(document.get("paths"), dict) and document["paths"]
                and isinstance(document.get("info"), dict), "Complete OpenAPI export required")
        document["info"].pop("version", None)
    new_paths = candidate["paths"].keys() - previous["paths"].keys()
    require(all(path.startswith("/api/v1/internal/") or path == "/auth/startup/identity/nightly-member"
                for path in new_paths), "The patch adds a public API operation")
    require(compatible(previous, candidate), "The patch changes an existing OpenAPI operation or schema")


def main(repository, tag, revision, digest, *, baseline_tag=None, baseline_revision=None, baseline_digest=None):
    require(repository in OWNERS, "Unexpected OCI owner repository")
    require(re.fullmatch(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", tag)
            and SHA.fullmatch(revision) and DIGEST.fullmatch(digest), "Exact patch tag, source and OCI digest required")

    require(isinstance(baseline_tag, str)
            and isinstance(baseline_revision, str) and SHA.fullmatch(baseline_revision)
            and isinstance(baseline_digest, str) and DIGEST.fullmatch(baseline_digest),
            "Approved prior version tag, source revision, and OCI digest required")
    approved_baseline_image = owner_runtime_reference(repository, baseline_tag)
    require(github(f"repos/{repository}/commits/{tag}")["sha"] == revision,
            "Candidate OCI source differs from the exact patch tag")
    old_image, old_source = baseline_image(repository, tag, fetch=github)
    require(old_image == approved_baseline_image and old_source == baseline_revision,
            "Approved baseline differs from the latest immutable stable release")
    new_image = owner_runtime_reference(repository, tag)
    compare(openapi(old_image, repository, old_source, expected_digest=baseline_digest),
            openapi(new_image, repository, revision, expected_digest=digest))
    print(f"{repository} {tag} preserves the existing OpenAPI contract of its immutable stable runtime.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository")
    parser.add_argument("tag")
    parser.add_argument("revision")
    parser.add_argument("digest")
    parser.add_argument("--baseline-tag", required=True, help="approved prior immutable version tag")
    parser.add_argument("--baseline-revision", required=True, help="approved prior release source revision")
    parser.add_argument("--baseline-digest", required=True, help="independently approved prior whole-image digest")
    try:
        main(**vars(parser.parse_args()))
    except (PolicyError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        detail = str(error) if isinstance(error, PolicyError) else type(error).__name__
        sys.exit("Owner patch admission refused. " + detail)
