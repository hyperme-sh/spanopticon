import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from component_release import admit_initial
import gateway_oci_successor
import initial_oci_release as policy


class InitialOciReleaseTest(unittest.TestCase):
    def setUp(self):
        checkout = tempfile.TemporaryDirectory()
        self.addCleanup(checkout.cleanup)
        self.root = Path(checkout.name)
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        self.write('pyproject.toml', '[project]\nversion="0.1.0"\n')
        self.write('release-policy.json', {
            'schema_version': 1, 'repository': policy.OWNER, 'component': 'hypermesh-gateway',
            'line': '0.1', 'version_files': ['pyproject.toml'],
        })
        self.contract = '{"public_api":{"read":"str"}}\n'
        self.write('releases/prepared/contract.json', self.contract)
        self.source = self.commit()
        self.digest = 'a' * 64
        self.write_candidate(self.contract, policy.IMAGE_REPOSITORY, self.digest)
        self.write('releases/candidate/oci-source.json', {
            'source_revision': self.source, 'run_id': 42, 'run_attempt': 2,
        })
        self.revision = self.commit()
        self.releases = []
        self.build = {
            'id': 42, 'run_attempt': 2, 'repository': {'full_name': policy.OWNER},
            'head_repository': {'full_name': policy.OWNER}, 'path': policy.BUILD_WORKFLOW,
            'head_sha': self.source, 'head_branch': 'main', 'event': 'push',
            'status': 'completed', 'conclusion': 'success',
        }
        self.jobs = {'total_count': 3, 'jobs': [
            {'name': name, 'head_sha': self.source, 'run_id': 42, 'run_attempt': 2,
             'status': 'completed', 'conclusion': 'success'}
            for name in ('package', 'publish', f'Qualified OCI sha256:{self.digest}')
        ]}

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.root, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'Fixture')
        return self.git('rev-parse', 'HEAD')

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))

    def write_candidate(self, contract, image, digest):
        self.write('releases/candidate/contract.json', contract)
        self.write('releases/candidate/release.json', {
            'schema_version': 1, 'line': '0.1', 'components': {'hypermesh-gateway': {
                'version': '0.1.0', 'contract': 'contract.json',
                'contract_sha256': hashlib.sha256(contract.encode()).hexdigest(),
                'artifact': {'kind': 'container', 'uri': f'{image}@sha256:{digest}', 'sha256': digest},
            }},
        })

    def fetch(self, path, *, document_type=dict):
        root = f'repos/{policy.OWNER}'
        return {
            f'{root}/releases?per_page=100&page=1': self.releases,
            f'{root}/actions/runs/42/attempts/2': self.build,
            f'{root}/actions/runs/42/attempts/2/jobs?per_page=100': self.jobs,
        }[path]

    def admit(self, *, ref='refs/heads/main', repository=policy.OWNER):
        return policy.admit(self.root, repository, '0.1', 'v0.1.0', self.revision, ref, fetch=self.fetch,
                            resolve=lambda image: f'sha256:{self.digest}')

    def test_qualified_image_is_admitted_from_main_and_its_exact_tag(self):
        expected = ('v0.1.0', f'{policy.IMAGE_REPOSITORY}:v0.1.0', self.source, f'sha256:{self.digest}')
        self.assertEqual(self.admit(), expected)
        self.git('tag', '-a', '-m', 'fixture release', 'v0.1.0')
        self.assertEqual(self.admit(ref='refs/tags/v0.1.0'), expected)
        with self.assertRaisesRegex(ValueError, 'Stable tag already exists'):
            self.admit()

    def test_non_owner_and_package_entry_point_refuse_oci(self):
        with self.assertRaisesRegex(ValueError, 'Gateway owner only'):
            self.admit(repository='example/gateway')
        with self.assertRaisesRegex(ValueError, 'package distribution'):
            admit_initial(self.root, policy.OWNER, '0.1', 'v0.1.0')

    def test_prior_stable_history_blocks_oci_bootstrap(self):
        self.releases = [{'prerelease': False}]
        with self.assertRaisesRegex(ValueError, 'baseline is required'):
            self.admit()
        self.releases = [{'prerelease': True}]
        self.git('tag', 'v0.0.1', self.source)
        with self.assertRaisesRegex(ValueError, 'Stable tag already exists'):
            self.admit()

    def test_the_exact_published_first_release_can_be_admitted(self):
        self.git('tag', 'v0.1.0')
        release = {'tag_name': 'v0.1.0', 'prerelease': False, 'draft': False, 'immutable': True}
        self.releases = [release]
        self.assertEqual(self.admit(ref='refs/tags/v0.1.0')[0], 'v0.1.0')
        for bad in (
            {'immutable': False}, {'draft': True}, {'tag_name': 'v0.0.1'},
        ):
            self.releases = [{**release, **bad}]
            with self.assertRaisesRegex(ValueError, 'baseline is required'):
                self.admit(ref='refs/tags/v0.1.0')
        self.releases = [release, {**release, 'tag_name': 'v0.0.1'}]
        with self.assertRaisesRegex(ValueError, 'baseline is required'):
            self.admit(ref='refs/tags/v0.1.0')

    def test_moved_tag_and_changed_source_are_refused(self):
        self.git('tag', 'v0.1.0', self.source)
        with self.assertRaisesRegex(ValueError, 'different revision'):
            self.admit(ref='refs/tags/v0.1.0')
        self.git('tag', '-d', 'v0.1.0')
        self.write('gateway.py', 'print("different runtime")\n')
        self.revision = self.commit()
        with self.assertRaisesRegex(ValueError, 'outside release metadata'):
            self.admit()

    def test_wrong_contract_and_image_are_refused(self):
        self.write_candidate('{"different":true}\n', policy.IMAGE_REPOSITORY, self.digest)
        self.revision = self.commit()
        with self.assertRaisesRegex(ValueError, 'differs from the qualified build contract'):
            self.admit()
        self.write_candidate(self.contract, 'ghcr.io/example/gateway', self.digest)
        self.revision = self.commit()
        with self.assertRaisesRegex(ValueError, 'owner OCI image'):
            self.admit()

    def test_only_the_version_tag_can_supply_the_qualified_manifest(self):
        image = f'{policy.IMAGE_REPOSITORY}:v0.1.0'
        with patch.object(policy, 'verify_build'), patch.object(policy, 'verify_checkout'):
            component = policy.initial_component(self.root, policy.OWNER, '0.1', 'v0.1.0')
            with self.assertRaisesRegex(ValueError, 'version tag differs'):
                policy.verify_candidate_image(
                    self.root, component, self.revision, 'refs/tags/v0.1.0', self.fetch,
                    resolve=lambda value: '',
                )
            resolver = Mock(return_value=f'sha256:{self.digest}')
            policy.verify_candidate_image(self.root, component, self.revision, 'refs/tags/v0.1.0',
                                          self.fetch, resolve=resolver)
            resolver.assert_called_once_with(image)
            component['artifact']['uri'] = f'{policy.IMAGE_REPOSITORY}:sha-{self.source}'
            with self.assertRaisesRegex(ValueError, 'requested version tag'):
                policy.verify_candidate_image(self.root, component, self.revision, 'refs/tags/v0.1.0',
                                              self.fetch, resolve=resolver)

    def test_owner_build_is_bound_to_workflow_revision_and_attempt(self):
        for field, value in (('event', 'pull_request'), ('head_branch', 'feature'),
                             ('head_sha', 'f' * 40), ('run_attempt', 1),
                             ('path', '.github/workflows/other.yml'),
                             ('head_repository', {'full_name': 'example/gateway'})):
            with self.subTest(field=field):
                original = self.build[field]
                self.build[field] = value
                with self.assertRaisesRegex(ValueError, 'successful owner main Gateway package build'):
                    self.admit()
                self.build[field] = original

    def test_job_list_and_qualified_digest_fail_closed(self):
        self.jobs['total_count'] = 4
        with self.assertRaisesRegex(ValueError, 'Incomplete Gateway build job inventory'):
            self.admit()
        self.jobs['total_count'] = 3
        job = self.jobs['jobs'][-1]
        job['run_attempt'] = 1
        with self.assertRaisesRegex(ValueError, 'qualification must all succeed'):
            self.admit()
        job['run_attempt'] = 2
        job['name'] = 'Qualified OCI sha256:' + 'b' * 64
        with self.assertRaisesRegex(ValueError, 'qualified OCI digest is missing'):
            self.admit()


class ReleaseWorkflowTest(unittest.TestCase):
    def test_oci_admission_commands_output_the_version_tag_and_digest_separately(self):
        source = 'a' * 40
        image = f'{policy.IMAGE_REPOSITORY}:v0.1.0'
        digest = 'sha256:' + 'b' * 64
        common_args = ['--repository-root', '.', '--repository', policy.OWNER, '--line', '0.1',
                       '--requested-version', 'v0.1.0', '--revision', source, '--ref', 'refs/heads/main']
        for command, extra_args in (
            (policy, []),
            (gateway_oci_successor, ['--baseline-root', 'baseline', '--baseline-revision', 'c' * 40]),
        ):
            with self.subTest(command=command.__name__), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / 'output'
                with (patch.object(sys, 'argv', [command.__name__, *common_args, *extra_args]),
                      patch.object(command, 'admit', return_value=('v0.1.0', image, source, digest)),
                      patch.dict(os.environ, {'GITHUB_OUTPUT': str(output)}), patch('builtins.print')):
                    command.main()
                self.assertEqual(output.read_text().splitlines(), [
                    f'image-reference={image}', f'image-digest={digest}', f'source-revision={source}',
                ])

    def test_spanopticon_owns_image_admission(self):
        workflows = Path(__file__).resolve().parents[1] / '.github/workflows'
        for name in ('component-release.yml', 'initial-oci-release.yml', 'gateway-oci-successor.yml'):
            self.assertFalse((workflows / name).exists(), name)
        for name in ('admit-component-images.yml', 'admit-gateway-image.yml'):
            with self.subTest(name=name):
                document = yaml.load((workflows / name).read_text(), Loader=yaml.BaseLoader)
                self.assertEqual(set(document['on']), {'workflow_dispatch'})
                self.assertTrue(all(value == 'read' for value in document['permissions'].values()))
                job = document['jobs']['admit']
                self.assertIn("github.repository == 'hyperme-sh/spanopticon'", job['if'])
                self.assertIn("github.ref == 'refs/heads/main'", job['if'])
