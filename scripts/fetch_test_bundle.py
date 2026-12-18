#!/usr/bin/env python3
"""Resolve a GHCR test selector once and download a verified deployment bundle."""
import argparse
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deployment.registry import GHCR, fetch_test
from deployment.archive import export_test


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository',required=True)
    parser.add_argument('--selector',default='latest')
    parser.add_argument('--next',required=True,dest='next_version')
    destination=parser.add_mutually_exclusive_group(required=True)
    destination.add_argument('--output',type=Path)
    destination.add_argument('--export-archive', action='store_true', help='Export to TEST_BUNDLE_ARCHIVE_OUTPUT')
    destination.add_argument('--archive', type=Path, help='Confirm TEST_BUNDLE_ARCHIVE_OUTPUT and export')
    args=parser.parse_args(argv)
    archive = None
    if args.export_archive or args.archive is not None:
        configured = os.environ.get('TEST_BUNDLE_ARCHIVE_OUTPUT')
        if not configured:
            parser.error('Set TEST_BUNDLE_ARCHIVE_OUTPUT to a .tar.gz or .zip path')
        archive = Path(configured).absolute()
        if args.archive is not None and args.archive.absolute() != archive:
            parser.error('Archive must match TEST_BUNDLE_ARCHIVE_OUTPUT')
    try:
        client=GHCR(args.repository,os.environ.get('GHCR_USERNAME'),os.environ.get('GHCR_TOKEN'))
        if archive is not None:
            selection=export_test(args.repository,args.selector,args.next_version,archive,client)
        else:
            selection=fetch_test(args.repository,args.selector,args.next_version,args.output,client)
    except (ValueError,OSError,TypeError,KeyError,RecursionError) as error:
        parser.exit(1,f'Test fetch rejected: {error}\n')
    print(selection['bundle_reference'])


if __name__=='__main__':main()
