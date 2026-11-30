#!/usr/bin/env python3
"""Verify the owner-published GHCR version tags in a coordinated release bundle."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release.policy import PolicyError, container_reference, require, validate


def manifest_digest(image):
    try:
        return subprocess.run(
            ['docker', 'buildx', 'imagetools', 'inspect', '--format', '{{.Manifest.Digest}}', image],
            check=True, capture_output=True, text=True, timeout=60,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        raise PolicyError(f'Unable to read the OCI manifest for {image}') from None


def pull_and_verify(image, expected_digest):
    repository = image.rpartition(':')[0]
    try:
        subprocess.run(['docker', 'pull', '--quiet', image], check=True, capture_output=True, timeout=180)
        inspected = subprocess.run(
            ['docker', 'image', 'inspect', '--format', '{{json .RepoDigests}}', image],
            check=True, capture_output=True, text=True, timeout=20,
        )
        digests = json.loads(inspected.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise PolicyError(f'Unable to pull and verify {image}') from None
    require(isinstance(digests, list) and f'{repository}@{expected_digest}' in digests,
            f'{image}: published version tag differs from the qualified manifest digest')


def admit(previous, candidate, *, verify=pull_and_verify):
    bundle = validate(previous, candidate)
    images = {}
    for name, component in bundle['components'].items():
        artifact = component['artifact']
        if artifact['kind'] != 'container':
            continue
        image = container_reference(artifact, component['version'])
        expected_tag = 'v' + component['version']
        require(image == artifact['uri'] and image.startswith('ghcr.io/hyperme-sh/')
                and image.rpartition(':')[2] == expected_tag,
                f'{name}: candidate must declare its GHCR v{component["version"]} image tag')
        expected_digest = f'sha256:{artifact["sha256"]}'
        verify(image, expected_digest)
        images[name] = (image, expected_digest)
    require(images, 'Bundle contains no container images to admit')
    return images


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    args = parser.parse_args()
    try:
        admitted = admit(args.previous, args.candidate)
    except (PolicyError, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f'Component image admission rejected: {error}\n')
    for name, (image, digest) in admitted.items():
        print(f'{name}: {image} verified as {digest}')


if __name__ == '__main__':
    main()
