import copy
import json
from pathlib import Path
from subprocess import CalledProcessError
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import gateway_oci_successor as policy
from release.policy import load_bundle

ACCEPTED = ROOT / 'tests/fixtures/gateway-releases/accepted.json'
CANDIDATE = ROOT / 'tests/fixtures/gateway-releases/candidate.json'


class GatewayOciSuccessorTest(unittest.TestCase):
    def setUp(self):
        self.before = {'openapi': '3.1.0', 'info': {'title': 'Gateway', 'version': '0.1.0'},
                       'paths': {'/ready': {'get': {'security': [{'Bearer': []}]}}}}
        self.after = copy.deepcopy(self.before)
        self.after['info']['version'] = '0.2.0'

    def test_only_the_next_patch_or_minor_is_a_successor(self):
        policy.require_successor('0.2.0', '0.2.1')
        policy.require_successor('0.2.7', '0.2.8')
        policy.require_successor('0.1.7', '0.2.0')
        for candidate in ('0.1.9', '0.2.0', '0.2.2', '0.3.1', '0.4.0', '1.0.0'):
            with self.subTest(candidate=candidate):
                with self.assertRaisesRegex(ValueError, 'next patch or minor'):
                    policy.require_successor('0.2.0', candidate)

    def test_same_network_contract_preserves_the_runtime_version_check(self):
        policy.compare_api(self.before, self.after, '0.1.0', '0.2.0')
        with self.assertRaisesRegex(ValueError, 'reported version'):
            policy.compare_api(self.before, self.after, '0.1.0', '0.2.1')
        self.after['paths']['/ready']['get']['security'] = []
        with self.assertRaisesRegex(ValueError, 'published OpenAPI'):
            policy.compare_api(self.before, self.after, '0.1.0', '0.2.0')

    def test_contract_export_pulls_only_the_exact_owner_image_and_runs_offline(self):
        image = policy.IMAGE_REPOSITORY + ':v0.1.0'
        digest = 'sha256:' + 'a' * 64
        with patch.object(policy.subprocess, 'run', side_effect=[
            SimpleNamespace(stdout=f'Digest: {digest}\n'.encode()),
            SimpleNamespace(stdout=json.dumps(self.before).encode()),
        ]) as command:
            self.assertEqual(policy.read_openapi(image, digest), self.before)
        pull, run = (call.args[0] for call in command.call_args_list)
        self.assertEqual(pull[-1], image)
        self.assertIn(image, run)
        for flag in ('--network=none', '--cap-drop=ALL', '--pull=never', '--read-only'):
            self.assertIn(flag, run)
        with patch.object(policy.subprocess, 'run') as command:
            with self.assertRaisesRegex(ValueError, 'Gateway owner image'):
                policy.read_openapi(policy.IMAGE_REPOSITORY + ':test', digest)
        command.assert_not_called()

    def test_wrong_manifest_stops_before_running_the_image(self):
        image = policy.IMAGE_REPOSITORY + ':v0.1.0'
        digest = 'sha256:' + 'a' * 64
        with patch.object(policy.subprocess, 'run', return_value=SimpleNamespace(stdout=b'Digest: wrong')) as command:
            with self.assertRaisesRegex(ValueError, 'recorded manifest digest'):
                policy.read_openapi(image, digest)
        command.assert_called_once()

    def test_pull_access_denial_and_runtime_export_failure_are_distinct(self):
        image = policy.IMAGE_REPOSITORY + ':v0.1.0'
        digest = 'sha256:' + 'a' * 64
        denied = CalledProcessError(1, ['docker', 'pull'], stderr=b'denied: sensitive registry response')
        runtime_failure = CalledProcessError(1, ['docker', 'run'], stderr=b'sensitive runtime output')
        for effects, expected in (
            ([denied], 'Registry read access denied'),
            ([SimpleNamespace(stdout=f'Digest: {digest}\n'.encode()), runtime_failure],
             'Unable to export the runtime OpenAPI from verified image'),
        ):
            with patch.object(policy.subprocess, 'run', side_effect=effects):
                with self.assertRaisesRegex(ValueError, expected) as error:
                    policy.read_openapi(image, digest)
            self.assertNotIn('sensitive', str(error.exception))

    def test_candidate_and_accepted_tags_come_from_spanopticon_inventory(self):
        accepted = load_bundle(ACCEPTED)['components'][policy.COMPONENT]
        candidate = load_bundle(CANDIDATE)['components'][policy.COMPONENT]
        self.before['info']['version'] = accepted['version']
        self.after['info']['version'] = candidate['version']
        export = Mock(side_effect=[self.before, self.after])
        image, digest = policy.admit(
            ACCEPTED, CANDIDATE, f'v{candidate["version"]}',
            verify=lambda previous, component: policy.verify_gateway(previous, component, export=export),
        )
        self.assertEqual((image, digest), (candidate['artifact']['uri'], 'sha256:' + candidate['artifact']['sha256']))
        self.assertEqual(export.call_args_list, [
            call(accepted['artifact']['uri'], 'sha256:' + accepted['artifact']['sha256']),
            call(image, digest),
        ])

    def test_requested_tag_must_match_the_candidate_inventory(self):
        verify = Mock()
        with self.assertRaisesRegex(ValueError, 'must match the Spanopticon candidate inventory'):
            policy.admit(ACCEPTED, CANDIDATE, 'v99.0.0', verify=verify)
        verify.assert_not_called()

    def test_historical_accepted_digest_is_verified_using_its_version_tag(self):
        accepted = json.loads(ACCEPTED.read_text())
        baseline = accepted['components'][policy.COMPONENT]
        candidate = load_bundle(CANDIDATE)['components'][policy.COMPONENT]
        original_tag = baseline['artifact']['uri']
        baseline_digest = 'sha256:' + baseline['artifact']['sha256']
        baseline['artifact']['uri'] = f'{policy.IMAGE_REPOSITORY}@{baseline_digest}'
        self.before['info']['version'] = baseline['version']
        self.after['info']['version'] = candidate['version']
        export = Mock(side_effect=[self.before, self.after])
        with tempfile.TemporaryDirectory() as directory:
            previous = Path(directory) / 'release.json'
            previous.write_text(json.dumps(accepted))
            policy.admit(
                previous, CANDIDATE, f'v{candidate["version"]}',
                verify=lambda path, component: policy.verify_gateway(path, component, export=export),
            )
        self.assertEqual(export.call_args_list[0], call(original_tag, baseline_digest))

    def test_first_gateway_inventory_entry_requires_valid_runtime_openapi(self):
        baseline = ROOT / 'examples/releases/accepted/release.json'
        candidate = load_bundle(CANDIDATE)['components'][policy.COMPONENT]
        self.after['info']['version'] = candidate['version']
        image = candidate['artifact']['uri']
        digest = 'sha256:' + candidate['artifact']['sha256']
        export = Mock(return_value=self.after)
        self.assertEqual(policy.verify_gateway(baseline, candidate, export=export), (image, digest))
        export.assert_called_once_with(image, digest)
        export.return_value = self.before
        with self.assertRaisesRegex(ValueError, 'reported version'):
            policy.verify_gateway(baseline, candidate, export=export)

    def test_gateway_requires_the_owner_version_tag(self):
        candidate = load_bundle(CANDIDATE)['components'][policy.COMPONENT]
        candidate['artifact']['uri'] = policy.IMAGE_REPOSITORY + ':test'
        export = Mock()
        with self.assertRaisesRegex(ValueError, 'owner OCI version tag'):
            policy.verify_gateway(ACCEPTED, candidate, export=export)
        export.assert_not_called()
