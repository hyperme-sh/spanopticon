#!/usr/bin/env python3
"""Validate or apply an already fetched test bundle using Compose or Helm."""
import argparse
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from assurance import load
from deployment.runtime import deploy


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle',required=True,type=Path)
    parser.add_argument('--engine',required=True,choices=['compose','helm'])
    parser.add_argument('--name',required=True)
    parser.add_argument('--context', help='Confirm the Docker or Kubernetes context set in TEST_DEPLOY_CONTEXT')
    parser.add_argument('--assurance-config',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--apply',action='store_true',help='Apply to the explicitly selected test context')
    parser.add_argument('--timeout',type=int,default=180)
    args=parser.parse_args(argv)
    context = os.environ.get('TEST_DEPLOY_CONTEXT')
    if not context or context.startswith('-') or any(not char.isprintable() or char.isspace() for char in context):
        parser.error('Set TEST_DEPLOY_CONTEXT to an explicit test context')
    if args.context is not None and args.context != context:
        parser.error('Context must match TEST_DEPLOY_CONTEXT')
    try:
        result=deploy(args.bundle,args.engine,args.name,load(args.assurance_config),args.output,
                      apply=args.apply,context=context,timeout=args.timeout)
    except (ValueError,OSError,TypeError,KeyError,RecursionError) as error:
        parser.exit(1,f'Test deployment rejected: {error}\n')
    print(result['result'])


if __name__=='__main__':main()
