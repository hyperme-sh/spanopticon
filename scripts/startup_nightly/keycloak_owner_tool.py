"""Locate the startup owner command script inside pinned Keycloak tooling."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def resolve_startup_tool(tooling: Path) -> Path:
    root = tooling.resolve(strict=True)
    matches = sorted(path for path in root.rglob("startup_identity.py") if path.is_file())
    if len(matches) != 1:
        raise ValueError("startup_identity.py missing from pinned Keycloak tooling")
    return matches[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tooling", type=Path, required=True)
    args = parser.parse_args()
    print(resolve_startup_tool(args.tooling))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())