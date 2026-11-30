import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from admit_component_images import admit
from release.policy import PolicyError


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
        self.resolve = Mock(return_value='sha256:' + 'b' * 64)

    def admit(self):
        self.candidate.write_text(json.dumps(self.bundle))
        return admit(self.previous, self.candidate, resolve=self.resolve)

    def test_resolves_the_same_tag_the_bundle_renders(self):
        admitted = self.admit()
        self.assertEqual(set(admitted), {'api', 'worker'})
        self.assertEqual(admitted['api'], ('ghcr.io/hyperme-sh/api:v1.4.1', self.resolve.return_value))
        self.assertEqual([call.args[0] for call in self.resolve.call_args_list],
                         ['ghcr.io/hyperme-sh/api:v1.4.1', 'ghcr.io/hyperme-sh/worker:v1.4.5'])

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
                self.resolve.assert_not_called()

    def test_refuses_a_version_tag_resolving_to_different_bytes(self):
        self.resolve.return_value = 'sha256:' + 'f' * 64
        with self.assertRaisesRegex(PolicyError, 'differs from the qualified manifest digest'):
            self.admit()
