#!/usr/bin/env python3
"""Publish qualified main-run fleet artifacts; never publish a stable tag."""
import argparse
import json
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deployment.publish import publish


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    if not os.environ.get('RUNNER_TEMP'):
        parser.error('The publisher requires the GitHub Actions runner directory')
    directory = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    with (directory / 'fleet-publication.json').open('x', encoding='utf-8') as stream:
        result = publish(directory / 'fleet-test-bundle')
        stream.write(json.dumps(result,sort_keys=True,indent=2)+'\n')
    print(result['bundle_reference'])


if __name__=='__main__':main()
