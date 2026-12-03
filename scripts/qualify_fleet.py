#!/usr/bin/env python3
"""Validate reviewed fleet inputs or qualify their exact bytes in disposable runtimes."""
import argparse
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deployment.qualify import assemble_input,qualify


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs',type=Path,default=Path('fleet'))
    parser.add_argument('--output', type=Path, help='Validation output or confirmation of the runner bundle path')
    parser.add_argument('--validate-only',action='store_true')
    parser.add_argument('--kube-context')
    args=parser.parse_args(argv)
    if args.validate_only:
        if args.output is None:
            parser.error('--validate-only requires --output')
        assemble_input(args.inputs,args.output,os.environ)
        print('Fleet assets validated; no runtime qualification or publication')
    else:
        runner_temp = os.environ.get('RUNNER_TEMP')
        if not runner_temp:
            parser.error('Fleet qualification requires the GitHub Actions runner directory')
        configured_output = Path(runner_temp).resolve(strict=True) / 'fleet-test-bundle'
        if args.output is not None and args.output.absolute() != configured_output:
            parser.error('Runtime bundle output must match the configured runner path')
        qualify(args.inputs, configured_output, kube_context=args.kube_context)
        print('Exact fleet bundle passed Compose readiness, Helm install and upgrade')


if __name__=='__main__':main()
