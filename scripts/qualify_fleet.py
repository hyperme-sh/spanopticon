#!/usr/bin/env python3
"""Validate reviewed fleet inputs or qualify their exact bytes in disposable runtimes."""
import argparse
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deployment.qualify import assemble_input,qualify

FLEET_INPUTS = Path(__file__).resolve().parents[1] / 'fleet'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, help='Confirm the configured fleet input directory')
    parser.add_argument('--output', type=Path, help='Confirm the configured output directory')
    parser.add_argument('--validate-only',action='store_true')
    parser.add_argument('--kube-context')
    args=parser.parse_args(argv)
    runner_temp = os.environ.get('RUNNER_TEMP')
    input_directory = FLEET_INPUTS
    if args.validate_only:
        input_directory = Path(os.environ.get('FLEET_VALIDATION_INPUTS', FLEET_INPUTS)).absolute()
        default_output = Path(runner_temp or Path.cwd()).resolve(strict=True) / 'fleet-validation'
        output_directory = Path(os.environ.get('FLEET_VALIDATION_OUTPUT', default_output)).absolute()
    else:
        if not runner_temp:
            parser.error('Fleet qualification requires the GitHub Actions runner directory')
        output_directory = Path(runner_temp).resolve(strict=True) / 'fleet-test-bundle'
    if args.inputs is not None and args.inputs.absolute() != input_directory:
        parser.error('Input argument must match the configured fleet directory')
    if args.output is not None and args.output.absolute() != output_directory:
        parser.error('Output argument must match the configured fleet directory')
    if args.validate_only:
        assemble_input(input_directory, output_directory, os.environ)
        print('Fleet assets validated without runtime qualification or publication')
    else:
        qualify(input_directory, output_directory, kube_context=args.kube_context)
        print('Exact fleet bundle passed Compose readiness, Helm install and upgrade')


if __name__=='__main__':main()
