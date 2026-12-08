#!/usr/bin/env python3
"""Verify local first-build inputs without inventing a stable release baseline."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release.accepted import ApprovedOwnerRuntime
from release.preparation import prepare


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('candidate', 'source-root'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--provenance', type=Path, help='Confirm RELEASE_PREPARATION_FILE')
    parser.add_argument('--baseline-root', type=Path)
    parser.add_argument('--repository')
    parser.add_argument('--baseline-tag', help='independently approved owner version tag')
    parser.add_argument('--baseline-revision', help='independently approved owner source revision')
    parser.add_argument('--baseline-digest', help='independently approved owner whole-image digest')
    args = parser.parse_args(argv)
    fields = (args.baseline_tag, args.baseline_revision, args.baseline_digest)
    approved_owner_runtime = None
    if any(value is not None for value in fields):
        if not args.repository or not all(value for value in fields):
            parser.error('Approved owner baseline requires repository, tag, revision, and digest')
        # These are independently supplied by the caller, not loaded from the
        # candidate or baseline checkout.
        approved_owner_runtime = ApprovedOwnerRuntime(args.repository, *fields)
    provenance = Path(os.environ.get('RELEASE_PREPARATION_FILE', 'preparation.json')).absolute()
    if args.provenance is not None and args.provenance.absolute() != provenance:
        parser.error('Preparation file must match RELEASE_PREPARATION_FILE')
    try:
        result = prepare(args.candidate, provenance, args.source_root,
                         baseline_root=args.baseline_root, repository=args.repository,
                         approved_owner_runtime=approved_owner_runtime)
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError):
        parser.exit(1, 'Preparation rejected: invalid source, lock, contract or artifact inputs\n')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
