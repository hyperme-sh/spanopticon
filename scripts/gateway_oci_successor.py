"""Verify the Gateway version tags in Spanopticon's release inventory."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release.policy import PolicyError, container_reference, load_bundle, require, same_json, validate, version


COMPONENT = 'hypermesh-gateway'
IMAGE_REPOSITORY = 'ghcr.io/hyperme-sh/hypermesh-gateway/runtime'
OPENAPI = ('import json, sys; from hypermesh_gateway_service.app import app; '
           'json.dump(app.openapi(), sys.stdout, sort_keys=True)')


def read_openapi(image, digest):
    tag = image.removeprefix(IMAGE_REPOSITORY + ':')
    require(image == f'{IMAGE_REPOSITORY}:{tag}'
            and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag),
            'Expected a version tag on the Gateway owner image')
    try:
        subprocess.run(['docker', 'pull', '--quiet', '--platform', 'linux/amd64', image],
                       capture_output=True, check=True, timeout=90)
        resolved = subprocess.run(
            ['docker', 'image', 'inspect', '--format', '{{json .RepoDigests}}', image],
            check=True, capture_output=True, timeout=20,
        )
        repo_digests = json.loads(resolved.stdout)
        require(isinstance(repo_digests, list) and f'{IMAGE_REPOSITORY}@{digest}' in repo_digests,
                'Gateway version tag differs from its recorded manifest digest')
        result = subprocess.run(
            ['docker', 'run', '--rm', '--pull=never', '--platform', 'linux/amd64', '--network=none',
             '--cap-drop=ALL', '--security-opt=no-new-privileges', '--read-only', '--tmpfs',
             '/tmp:rw,nosuid,nodev,noexec,size=16m', '--entrypoint', '/app/.venv/bin/python',
             image, '-I', '-B', '-c', OPENAPI],
            check=True, capture_output=True, timeout=30,
        )
        require(len(result.stdout) <= 1024 * 1024, 'Gateway OpenAPI export exceeds the size limit')
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError, UnicodeDecodeError):
        raise PolicyError('Unable to read the qualified Gateway runtime OpenAPI') from None


def require_openapi(document, expected):
    require(isinstance(document, dict) and document.get('openapi') == '3.1.0'
            and isinstance(document.get('paths'), dict) and bool(document['paths'])
            and isinstance(document.get('info'), dict) and document['info'].get('version') == expected,
            'Gateway runtime API or its reported version differs from its release')


def compare_api(before, after, previous, candidate):
    require_openapi(before, previous)
    require_openapi(after, candidate)

    def without_version(document):
        return {**document, 'info': {key: value for key, value in document['info'].items() if key != 'version'}}
    require(same_json(without_version(before), without_version(after)),
            'Gateway OCI successor changed the published OpenAPI contract')


def require_successor(previous, candidate):
    major, minor, patch = version(previous)
    allowed = {(major, minor, patch + 1), (major, minor + 1, 0)}
    require(version(candidate) in allowed,
            'Gateway OCI successor must be the next patch or minor from its accepted baseline')


def image_identity(component, *, accepted=False):
    artifact = component['artifact']
    image = f'{IMAGE_REPOSITORY}:v{component["version"]}'
    require(artifact['kind'] == 'container', 'Gateway inventory must record a container artifact')
    reference = container_reference(artifact, component['version']) if accepted else artifact['uri']
    require(reference == image,
            'Gateway inventory must record the owner OCI version tag')
    return image, f'sha256:{artifact["sha256"]}'


def verify_gateway(previous, candidate, *, export=read_openapi):
    accepted, _ = load_bundle(previous)
    baseline = accepted['components'].get(COMPONENT)
    image, digest = image_identity(candidate)
    if baseline is None or baseline['version'] == candidate['version']:
        require_openapi(export(image, digest), candidate['version'])
    else:
        require_successor(baseline['version'], candidate['version'])
        prior_image, prior_digest = image_identity(baseline, accepted=True)
        compare_api(export(prior_image, prior_digest), export(image, digest),
                    baseline['version'], candidate['version'])
    return image, digest


def admit(previous, candidate, requested, *, verify=verify_gateway):
    bundle = validate(previous, candidate)
    component = bundle['components'].get(COMPONENT)
    require(component is not None and requested == f'v{component["version"]}',
            'Requested Gateway version tag must match the Spanopticon candidate inventory')
    return verify(previous, component)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--version', required=True)
    args = parser.parse_args()
    try:
        image, digest = admit(args.previous, args.candidate, args.version)
    except (PolicyError, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        parser.exit(1, f'Gateway OCI successor admission rejected: {error}\n')
    print(f'{image}: manifest {digest} and runtime API verified')


if __name__ == '__main__':
    main()
