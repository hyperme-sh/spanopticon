#!/usr/bin/env python3
"""Verify local first-build inputs without inventing a stable release baseline."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release.preparation import prepare


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('candidate', 'source-root'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--provenance', type=Path, help='Confirm RELEASE_PREPARATION_FILE')
    parser.add_argument('--baseline-root', type=Path)
    parser.add_argument('--repository')
    parser.add_argument('--baseline-tag', help='approved owner version tag')
    args = parser.parse_args(argv)
    if args.baseline_tag is not None and not args.repository:
        parser.error('Owner baseline tag requires the repository')
    provenance = Path(os.environ.get('RELEASE_PREPARATION_FILE', 'preparation.json')).absolute()
    if args.provenance is not None and args.provenance.absolute() != provenance:
        parser.error('Preparation file must match RELEASE_PREPARATION_FILE')
    try:
        result = prepare(args.candidate, provenance, args.source_root,
                         baseline_root=args.baseline_root, repository=args.repository,
                         baseline_tag=args.baseline_tag)
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError):
        parser.exit(1, 'Preparation rejected: invalid source, lock, contract or artifact inputs\n')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
