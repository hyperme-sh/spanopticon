"""Read packaged seed-contract identities in an isolated, credential-free image."""

import hashlib
import subprocess
import json
import re


def contract(image, execute):
    code = "from importlib.resources import files;import hashlib,json;print(json.dumps({n:hashlib.sha256(files('user_service').joinpath(n).read_bytes()).hexdigest() for n in ('fixture_bootstrap.py','authority_schema.sql')}))"
    value = execute(
        "docker",
        "run",
        "--rm",
        "--pull",
        "never",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65532:65532",
        "--entrypoint",
        "/app/.venv/bin/python",
        image,
        "-I",
        "-c",
        code,
    )
    if isinstance(value, (bytes, str)):
        value = json.loads(value)
    if (
        not isinstance(value, dict)
        or set(value) != {"fixture_bootstrap.py", "authority_schema.sql"}
        or any(
            not isinstance(v, str) or re.fullmatch("[a-f0-9]{64}", v) is None
            for v in value.values()
        )
    ):
        raise ValueError("Exact packaged User seed contract required")
    return value


def matches_config(image, info, expected):
    """Verify the image config under classic Docker and the containerd image store."""
    if info["Id"] == expected:
        return True
    pinned = image.rsplit("@", 1)[-1]
    if not re.fullmatch("sha256:[0-9a-f]{64}", pinned) and image in (
        info.get("RepoTags") or []
    ):
        pinned = info.get("Descriptor", {}).get("digest", "")
    if (
        not re.fullmatch("sha256:[0-9a-f]{64}", pinned)
        or info["Id"] != pinned
        or info.get("Descriptor", {}).get("digest") != pinned
    ):
        return False
    raw = subprocess.check_output(
        ["ctr", "-n", "moby", "content", "get", pinned], timeout=30
    )
    return (
        "sha256:" + hashlib.sha256(raw).hexdigest() == pinned
        and json.loads(raw).get("config", {}).get("digest") == expected
    )


USER_TEST_CHANNEL = "ghcr.io/hyperme-sh/user-service/runtime:latest"


def channel_declaration(path):
    expected = {"repository": "hyperme-sh/user-service", "image": USER_TEST_CHANNEL}
    if json.loads(path.read_bytes()) != expected:
        raise ValueError("The User helper must follow the owner TEST channel")
    return expected


def channel_artifact(g, declaration):
    reference = declaration["image"]
    if reference != USER_TEST_CHANNEL:
        raise ValueError("The User helper must follow the owner TEST channel")
    image = g["image_matches"](reference)
    revision = (
        image.get("Config", {})
        .get("Labels", {})
        .get("org.opencontainers.image.revision", "")
    )
    image_id = image.get("Id", "")
    if not re.fullmatch("sha256:[a-f0-9]{64}", image_id) or not re.fullmatch(
        "[a-f0-9]{40}", revision
    ):
        raise ValueError("The User TEST image does not record its binary and source")
    return {
        **declaration,
        "image": image_id,
        "image_id": image_id,
        "revision": revision,
    }
