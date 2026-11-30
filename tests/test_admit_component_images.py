import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from admit_component_images import admit, pull_and_verify
from release.policy import PolicyError, load_bundle


class ComponentImageAdmissionTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        shutil.copytree(ROOT / 'examples/releases', root / 'releases')
        self.previous = root / 'releases/accepted/release.json'
        self.candidate = root / 'releases/candidate/release.json'
        self.bundle = json.loads(self.candidate.read_text())
        for name, component in self.bundle['components'].items():
            component['artifact']['uri'] = f'ghcr.io/hyperme-sh/{name}:v{component["version"]}'
        self.verify = Mock()
        self.digest = 'sha256:' + 'b' * 64

    def admit(self):
        self.candidate.write_text(json.dumps(self.bundle))
        return admit(self.previous, self.candidate, verify=self.verify)

    def test_resolves_the_same_tag_the_bundle_renders(self):
        admitted = self.admit()
        self.assertEqual(set(admitted), {'api', 'worker'})
        self.assertEqual(admitted['api'], ('ghcr.io/hyperme-sh/api:v1.4.1', self.digest))
        self.assertEqual(self.verify.call_args_list,
                         [call('ghcr.io/hyperme-sh/api:v1.4.1', self.digest),
                          call('ghcr.io/hyperme-sh/worker:v1.4.5', self.digest)])

    def test_refuses_channel_digest_and_foreign_registry_selectors(self):
        for uri in (
            'ghcr.io/hyperme-sh/api:test',
            'ghcr.io/hyperme-sh/api:v1.4.2',
            'ghcr.io/hyperme-sh/api@sha256:' + 'b' * 64,
            'registry.example.org/hyperme-sh/api:v1.4.1',
        ):
            with self.subTest(uri=uri):
                self.bundle['components']['api']['artifact']['uri'] = uri
                with self.assertRaisesRegex(PolicyError, 'candidate must declare its GHCR'):
                    self.admit()
                self.verify.assert_not_called()

    def test_reuses_unchanged_historical_container_artifacts(self):
        accepted = json.loads(self.previous.read_text())
        worker = self.bundle['components']['worker']
        accepted['components']['worker'] = json.loads(json.dumps(worker))
        shutil.copyfile(self.candidate.parent / worker['contract'], self.previous.parent / worker['contract'])
        accepted['components']['worker']['artifact']['uri'] = (
            f'ghcr.io/hyperme-sh/worker@{self.digest}'
        )
        self.previous.write_text(json.dumps(accepted))
        self.assertIn('worker', self.admit())
        worker['artifact']['sha256'] = 'e' * 64
        with self.assertRaisesRegex(PolicyError, 'existing version is immutable'):
            self.admit()

    def test_pulls_and_verifies_the_selected_version_tag(self):
        image = 'ghcr.io/hyperme-sh/api:v1.4.1'
        for actual in (self.digest, 'sha256:' + 'f' * 64):
            with self.subTest(actual=actual), patch('admit_component_images.subprocess.run', return_value=
                    SimpleNamespace(stdout=f'Pulling image\nDigest: {actual}\nStatus: Downloaded\n')) as command:
                if actual == self.digest:
                    pull_and_verify(image, self.digest)
                else:
                    with self.assertRaisesRegex(PolicyError, 'differs from the qualified manifest digest'):
                        pull_and_verify(image, self.digest)
                self.assertEqual(command.call_args.args[0], ['docker', 'pull', image])

    def test_coordinated_admission_checks_gateway_openapi(self):
        previous = ROOT / 'releases/accepted/release.json'
        candidate = ROOT / 'releases/candidate/release.json'
        component = load_bundle(candidate)[0]['components']['hypermesh-gateway']
        identity = component['artifact']['uri'], 'sha256:' + component['artifact']['sha256']
        verify_gateway = Mock(return_value=identity)
        self.assertEqual(admit(previous, candidate, verify=self.verify, verify_gateway_image=verify_gateway),
                         {'hypermesh-gateway': identity})
        verify_gateway.assert_called_once_with(previous, component)
        self.verify.assert_not_called()
