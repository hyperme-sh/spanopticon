"""Locate the startup owner command script inside pinned Keycloak tooling."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


# Dependency of the Keycloak release in keycloak/tooling_source.json.
IDENTITY_RELEASE = "v0.16.1"
IDENTITY_REPO = "https://github.com/hyperme-sh/controlplane-identity.git"


def resolve_startup_tool(tooling: Path) -> Path:
    root = tooling.resolve(strict=True)
    matches = sorted(path for path in root.rglob("startup_identity.py") if path.is_file())
    if len(matches) != 1:
        raise ValueError("startup_identity.py missing from pinned Keycloak tooling")
    return matches[0]


def prepare_startup_tool(tooling: Path) -> Path:
    tool = resolve_startup_tool(tooling)
    # The owner subprocess receives no workspace PYTHONPATH. Stage the two
    # standard-library-only modules beside it without installing runner packages.
    package = tool.parent / "controlplane_identity"
    with tempfile.TemporaryDirectory(dir=tool.parent) as temporary:
        subprocess.run(
            ["git", "clone", "--quiet", "--depth=1", "--single-branch",
             "--branch", IDENTITY_RELEASE, IDENTITY_REPO, temporary],
            check=True, timeout=90, env={"PATH": os.defpath, "GIT_TERMINAL_PROMPT": "0"},
        )
        source = Path(temporary) / "src" / package.name
        package.mkdir()
        for name in ("__init__.py", "startup.py"):
            shutil.copyfile(source / name, package / name)
    subprocess.run(
        [sys.executable, "-B", "-S", str(tool), "--help"],
        env={"PATH": os.defpath}, stdout=subprocess.DEVNULL, timeout=15, check=True,
    )
    return tool


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tooling", type=Path, required=True)
    args = parser.parse_args()
    print(prepare_startup_tool(args.tooling))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())