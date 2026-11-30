#!/usr/bin/env python3
"""Bind release admission to owner package versions and a trusted baseline."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release.policy import PolicyError, contract_path, json_document, require, validate, version, load_bundle
from release.accepted import component_name, verify_accepted_record, github_json, REPOSITORY


def configuration(root, repository, line):
    root = Path(root).resolve()
    config = json_document(contract_path(root, 'release-policy.json'))
    require(config.get('schema_version') == 1, 'Unsupported component policy')
    require(config.get('repository') == repository, 'Policy repository identity mismatch')
    require(config.get('line') == line, 'Policy differs from synchronized release line')
    name = component_name(repository)
    require(config.get('component') == name, 'Policy component identity mismatch')
    files = config.get('version_files')
    require(isinstance(files, list) and files and len(files) == len(set(files)), 'Version files must be a nonempty unique list')
    versions = {}
    for relative in files:
        path = contract_path(root, relative)
        if path.name == 'pyproject.toml':
            value = tomllib.loads(path.read_text())['project']['version']
        elif path.name == 'package.json':
            value = json_document(path)['version']
        else:
            raise PolicyError('Unsupported version source')
        version(value)
        versions[relative] = value
    return config, versions


def release_required(current, previous, repository, line):
    _, versions = configuration(current, repository, line)
    # A candidate submission always needs admission, even without a version bump.
    if (Path(current) / 'releases/candidate/release.json').exists():
        return True
    for relative, value in versions.items():
        path = contract_path(Path(previous).resolve(), relative)
        old = (tomllib.loads(path.read_text())['project']['version']
               if path.name == 'pyproject.toml' else json_document(path)['version'])
        if value != old:
            return True
    return False


def admit(current, baseline, repository, line, requested_version=None):
    config, versions = configuration(current, repository, line)
    accepted = contract_path(Path(baseline).resolve(), 'releases/accepted/release.json')
    verify_accepted_record(baseline, repository, required=True)
    candidate = contract_path(Path(current).resolve(), 'releases/candidate/release.json')
    bundle = validate(accepted, candidate)
    require(bundle['line'] == line, 'Candidate is outside the synchronized release line')
    require(set(bundle['components']) == {config['component']}, 'Owner candidate must contain exactly its component')
    component = bundle['components'][config['component']]
    require(all(v == component['version'] for v in versions.values()),
            'Candidate version differs from an owning package version')
    if requested_version:
        requested_version = requested_version.removeprefix('v')
        version(requested_version)
        require(component['version'] == requested_version, 'Requested release/tag version differs from candidate')
    return component['version']


def candidate_component(current, repository, line, requested_version=None):
    require(REPOSITORY.fullmatch(repository), 'Invalid repository identity')
    config, versions = configuration(current, repository, line)
    bundle, _ = load_bundle(contract_path(Path(current).resolve(), 'releases/candidate/release.json'))
    require(bundle['line'] == line, 'Candidate is outside the synchronized release line')
    require(set(bundle['components']) == {config['component']}, 'Owner candidate must contain exactly its component')
    component = bundle['components'][config['component']]
    require(all(v == component['version'] for v in versions.values()), 'Candidate version differs from an owning package version')
    if requested_version:
        require(component['version'] == requested_version.removeprefix('v'), 'Requested release/tag version differs from candidate')
    return component


def initial_component(current, repository, line, requested_version=None):
    require(not (Path(current) / 'releases/accepted').exists(),
            'Initial admission cannot replace an accepted record')
    return candidate_component(current, repository, line, requested_version)


def require_no_stable_releases(repository, fetch=None, *, published_tag=None):
    fetch = fetch or (lambda path: github_json(path, document_type=list))
    for page in range(1, 101):
        releases = fetch(f'repos/{repository}/releases?per_page=100&page={page}')
        require(isinstance(releases, list) and len(releases) <= 100, 'Incomplete release inventory')
        for release in releases:
            require(isinstance(release, dict),
                    'Stable release exists or release classification is unknown; an accepted baseline is required')
            if (published_tag and release.get('tag_name') == published_tag
                    and release.get('immutable') is True and release.get('draft') is False
                    and release.get('prerelease') is False):
                published_tag = None
                continue
            require(release.get('prerelease') is True,
                    'Stable release exists or release classification is unknown; an accepted baseline is required')
        if len(releases) < 100:
            return
    raise PolicyError('Release inventory exceeds initial-admission limit')


def admit_initial(current, repository, line, requested_version=None, *, fetch=None):
    """Validate the first package declaration before publication."""
    component = initial_component(current, repository, line, requested_version)
    require(component['artifact']['kind'] == 'package', 'Initial package admission requires a package distribution')
    require_no_stable_releases(repository, fetch)
    return component['version']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository-root', type=Path, required=True)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--line', required=True)
    parser.add_argument('--previous-source', type=Path)
    parser.add_argument('--baseline-root', type=Path)
    parser.add_argument('--baseline-ref')
    parser.add_argument('--requested-version')
    parser.add_argument('--configuration-only', action='store_true')
    parser.add_argument('--initial-release', action='store_true')
    parser.add_argument('--verify-accepted-record', action='store_true')
    args = parser.parse_args()
    try:
        if args.verify_accepted_record:
            accepted = verify_accepted_record(args.repository_root, args.repository)
            print('Accepted stable release verified: ' + accepted if accepted else
                  'No accepted stable release recorded; development snapshots do not reserve stable versions.')
        elif args.configuration_only:
            require(args.previous_source is not None, 'Previous source checkout required')
            needed = release_required(args.repository_root, args.previous_source, args.repository, args.line)
            output = f'release-required={str(needed).lower()}\n'
            if os.environ.get('GITHUB_OUTPUT'):
                with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
                    stream.write(output)
            print(output.strip())
            print('Configuration checked only; this is not release acceptance.')
        elif args.initial_release:
            require(not args.baseline_ref and args.baseline_root is None, 'Initial admission cannot override a selected baseline')
            admitted = admit_initial(args.repository_root, args.repository, args.line, args.requested_version)
            print(f'{args.repository} {admitted}: initial declaration admitted; no compatibility claim or publication acceptance')
        else:
            require(isinstance(args.baseline_ref, str) and re.fullmatch('[0-9a-f]{40}', args.baseline_ref),
                    'Set SPANOPTICON_RELEASE_BASELINE_SHA to the immutable reviewed accepted-bundle commit; bootstrap is required')
            require(args.baseline_root is not None, 'Accepted baseline checkout required')
            accepted = admit(args.repository_root, args.baseline_root, args.repository, args.line, args.requested_version)
            print(f'{args.repository} {accepted}: declaration-level release admission passed; artifact/consumer qualification remains required')
    except (PolicyError, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f'Release admission rejected: {error}\n')


if __name__ == '__main__':
    main()
