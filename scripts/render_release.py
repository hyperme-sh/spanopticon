#!/usr/bin/env python3
"""Render generic deployment files only after coordinated release validation."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deployment.artifact_files import new_output, open_directory, open_regular, write_new
from release.policy import PolicyError, container_reference, contract_path, require, validate
from new_plane import artifact_manifests, manifests
import service_channels
from assurance import load, settings


def render(previous, candidate, output, assurance=None, *, services=None, repositories=None):
    settings(assurance)
    bundle = validate(previous, candidate)
    root = Path(candidate).resolve().parent
    runtime = None
    if services is not None or repositories is not None:
        runtime = service_channels.validate({service_channels.ASSET: services}, repositories)
        expected = {name for name, component in bundle['components'].items()
                    if component['artifact']['kind'] == 'container'}
        require(set(runtime) == expected, 'Runtime service set differs from container components')
        repositories = service_channels.document(repositories)
    prepared = {'contracts': {}}
    exported = copy.deepcopy(bundle)
    for name, component in bundle['components'].items():
        raw = contract_path(root, component['contract']).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == component['contract_sha256'],
                f'{name}: contract changed while rendering')
        relative = f'contracts/{name}.json'
        prepared['contracts'][f'{name}.json'] = raw
        exported['components'][name]['contract'] = relative
        if component['artifact']['kind'] == 'container':
            documents = (artifact_manifests(name, container_reference(component['artifact'], component['version']), assurance) if runtime is None
                         else manifests(name, runtime[name], assurance, repository=repositories[name]))
            for filename, document in documents.items():
                if filename == 'compose.yaml':
                    document['services'][name]['labels'] = {'org.opencontainers.image.version': component['version']}
                else:
                    for item in document['items']:
                        item.setdefault('metadata', {}).setdefault('annotations', {})['spanopticon.io/version'] = component['version']
                prepared.setdefault(name, {})[filename] = (json.dumps(document, indent=2) + '\n').encode()
    require(any('compose.yaml' in files for files in prepared.values()), 'No container components to render')
    output = Path(output)
    with new_output(output) as root:
        for name, files in prepared.items():
            os.mkdir(name, mode=0o700, dir_fd=root)
            with open_directory(name, dir_fd=root) as directory:
                for filename, data in files.items():
                    write_new(directory, filename, data)
        if services is not None:
            write_new(root, service_channels.ASSET, services)
        manifest = (json.dumps(exported, indent=2) + '\n').encode()
        write_new(root, 'release.json', manifest)
    return output


def read_runtime_input(path):
    with open_regular(path) as stream:
        data = stream.read(65537)
    require(len(data) <= 65536, 'Runtime configuration exceeds its size limit')
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--output', type=Path, help='Confirm RELEASE_RENDER_OUTPUT')
    parser.add_argument("--assurance-config", type=Path, required=True)
    parser.add_argument('--services', type=Path, help='Confirm the configured service channels file')
    parser.add_argument('--repositories', type=Path, help='Confirm the configured repository policy file')
    parser.add_argument('--artifact-qualification-only', action='store_true',
                        help='Historical isolated bundle qualification; not running service configuration')
    args = parser.parse_args(argv)
    output = Path(os.environ.get('RELEASE_RENDER_OUTPUT', 'rendered-release')).absolute()
    if args.output is not None and args.output.absolute() != output:
        parser.error('Output must match RELEASE_RENDER_OUTPUT')
    try:
        services = repositories = None
        if args.artifact_qualification_only:
            if args.services or args.repositories:
                parser.error('Choose runtime service configuration or isolated artifact qualification')
        else:
            directory = Path(os.environ.get('RELEASE_RUNTIME_DIRECTORY', Path.cwd())).resolve(strict=True)
            services_path = directory / service_channels.ASSET
            repositories_path = directory / 'approved-repositories.json'
            if args.services is not None and args.services.absolute() != services_path:
                parser.error('Service channels must match the configured runtime file')
            if args.repositories is not None and args.repositories.absolute() != repositories_path:
                parser.error('Repository policy must match the configured runtime file')
            services = read_runtime_input(services_path)
            repositories = read_runtime_input(repositories_path)
        print(render(args.previous, args.candidate, output, load(args.assurance_config),
                     services=services, repositories=repositories))
    except (PolicyError, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f'Render rejected: {error}\n')


if __name__ == '__main__':
    main()
