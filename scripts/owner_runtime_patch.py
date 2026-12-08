"""Admit a qualified owner OCI patch against the most recent immutable stable API.

The caller selects the prior and candidate by exact immutable published tags.
Docker verifies the retrieved content after selection; releases do not need
a runtime.json attachment or a caller-supplied digest or source revision.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release.accepted import owner_runtime_reference, verify_owner_runtime, verify_published_owner_tag
from release.policy import PolicyError, compatible, require, version


OWNERS = {
    "hyperme-sh/acl-service": "acl_service",
    "hyperme-sh/auth-service": "auth_service",
    "hyperme-sh/user-service": "user_service",
}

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


def openapi(image, repository, *, run=subprocess.run):
    local_image = verify_owner_runtime(image, repository, run=run)
    code = f"import json; from {OWNERS[repository]}.app import app; print(json.dumps(app.openapi()))"
    exported = run(["docker", "run", "--rm", "--pull=never", "--network", "none", "--read-only",
                    "--tmpfs", "/tmp:rw,nosuid,nodev,size=32m", "--cap-drop", "ALL",
                    "--security-opt", "no-new-privileges", "--entrypoint", "python",
                    local_image, "-I", "-B", "-c", code], check=True, capture_output=True, text=True, timeout=60)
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


def main(repository, tag, *, baseline_tag):
    wanted = owner_runtime_reference(repository, tag)
    old_image = owner_runtime_reference(repository, baseline_tag)
    prior = previous_release(repository, tag, github)
    require(prior["tag_name"] == baseline_tag,
            "Approved baseline differs from the latest immutable stable release")
    verify_published_owner_tag(repository, baseline_tag, fetch=github)
    verify_published_owner_tag(repository, tag, fetch=github)
    compare(openapi(old_image, repository), openapi(wanted, repository))
    print(f"{repository} {tag} preserves the existing OpenAPI contract of its immutable stable runtime.")


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository")
    parser.add_argument("tag")
    parser.add_argument("--baseline-tag", required=True, help="approved prior immutable version tag")
    try:
        main(**vars(parser.parse_args(argv)))
    except (PolicyError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        detail = str(error) if isinstance(error, PolicyError) else type(error).__name__
        sys.exit("Owner patch admission refused. " + detail)


if __name__ == "__main__":
    cli()
