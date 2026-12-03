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
    parser.add_argument('--name', help='Confirm TEST_DEPLOY_NAME')
    parser.add_argument('--context', help='Confirm the Docker or Kubernetes context set in TEST_DEPLOY_CONTEXT')
    parser.add_argument('--assurance-config',required=True,type=Path)
    parser.add_argument('--output', type=Path, help='Confirm the configured plan or apply output path')
    parser.add_argument('--apply',action='store_true',help='Apply to the explicitly selected test context')
    parser.add_argument('--timeout',type=int,default=180)
    args=parser.parse_args(argv)
    context = os.environ.get('TEST_DEPLOY_CONTEXT')
    if not context or context.startswith('-') or any(not char.isprintable() or char.isspace() for char in context):
        parser.error('Set TEST_DEPLOY_CONTEXT to an explicit test context')
    if args.context is not None and args.context != context:
        parser.error('Context must match TEST_DEPLOY_CONTEXT')
    name = os.environ.get('TEST_DEPLOY_NAME')
    if not name or (args.name is not None and args.name != name):
        parser.error('Set TEST_DEPLOY_NAME and supply a matching name if using --name')
    operation = 'apply' if args.apply else 'plan'
    output = Path(os.environ.get('TEST_DEPLOY_OUTPUT', f'{args.engine}-{operation}')).absolute()
    if args.output is not None and args.output.absolute() != output:
        parser.error('Output must match the configured deployment path')
    try:
        result=deploy(args.bundle,args.engine,name,load(args.assurance_config),output,
                      apply=args.apply,context=context,timeout=args.timeout)
    except (ValueError,OSError,TypeError,KeyError,RecursionError) as error:
        parser.exit(1,f'Test deployment rejected: {error}\n')
    print(result['result'])


if __name__=='__main__':main()
