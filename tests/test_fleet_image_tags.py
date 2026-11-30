"""Fleet selector contracts only; engines and registries are not started."""
from pathlib import Path
import re
import shutil
import subprocess
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
REPOSITORIES = {
    'gateway': 'ghcr.io/hyperme-sh/hypermesh-gateway/runtime',
    'plane': 'ghcr.io/hyperme-sh/hypermesh-plane/core',
}


class FleetImageTags(unittest.TestCase):
    def test_compose_owners_follow_independent_test_channels(self):
        for owner in ('gateway', 'plane'):
            document = yaml.safe_load((ROOT / f'fleet/{owner}/compose.yaml').read_text())
            rows = [v for v in document['services'].values() if REPOSITORIES[owner] in v.get('image', '')]
            self.assertTrue(rows)
            for row in rows:
                self.assertEqual(row['pull_policy'], 'always')
                self.assertEqual(row['image'], f'${{{owner.upper()}_IMAGE:-{REPOSITORIES[owner]}:test}}')
        plane = yaml.safe_load((ROOT / 'fleet/plane/compose.yaml').read_text())
        self.assertEqual(plane['services']['postgres']['image'], 'postgres:17')

    def test_registry_and_runtime_qualification_only_runs_on_main_push(self):
        workflow = yaml.load((ROOT / '.github/workflows/owner-images.yml').read_text(),
                             Loader=yaml.BaseLoader)
        self.assertEqual(set(workflow['on']), {'push'})
        self.assertEqual(workflow['on']['push']['branches'], ['main'])
        self.assertIn("github.ref == 'refs/heads/main'", workflow['jobs']['owner']['if'])
        validation = yaml.load((ROOT / '.github/workflows/validate.yml').read_text(),
                               Loader=yaml.BaseLoader)
        self.assertIn('pull_request', validation['on'])
        self.assertEqual(validation['permissions'], {'contents': 'read'})

    def test_helm_defaults_and_qualification_overrides_are_independent(self):
        for owner in ('gateway', 'plane'):
            value=yaml.safe_load((ROOT/f'fleet/{owner}/chart/values.yaml').read_text())
            self.assertEqual(value['imagePullPolicy'], 'Always')
            self.assertEqual(value['imageReference'], f'{REPOSITORIES[owner]}:test')
            sources=''.join(p.read_text() for p in (ROOT/f'fleet/{owner}/chart/templates').glob('*.yaml'))
            self.assertIn('image: {{ .Values.imageReference }}',sources)
            self.assertNotIn('spanopticon-hypermesh-',sources)
            self.assertEqual(sources.count('image: {{ .Values.imageReference }}'), sources.count('imagePullPolicy: {{ .Values.imagePullPolicy }}'))
        plane_chart = (ROOT / 'fleet/plane/chart/templates/runtime.yaml').read_text()
        self.assertRegex(plane_chart, r'(?m)^ +image: postgres:17$')
        self.assertIn("'imagePullPolicy=Never'", (ROOT/'scripts/qualify_plane_runtime.py').read_text())
        for filename in ('qualify_plane_runtime.py', 'check_owner_image_runtime.py'):
            self.assertIn("'pull_policy':'never'", (ROOT/'scripts'/filename).read_text())
        script=(ROOT/'scripts/check_published_deployment.sh').read_text()
        for owner in ('GATEWAY','PLANE'):
            self.assertIn(f'export {owner}_IMAGE="$image:$CANDIDATE"',script)
            self.assertIn(f'--set-string "imageReference=${owner}_IMAGE"',script)
        self.assertIn("'.destination+\":\"+$tag'",script)
        self.assertNotIn('.manifest_digest',script)
        self.assertNotIn('.config_digest',script)
        self.assertNotIn('cmp -s',script)

    def test_plane_fleet_assets_carry_no_hmac_ticket_key(self):
        forbidden = (
            'HYPERMESH_TICKET_HMAC_KEY',
            'ticket-key',
            'TEST_TICKET_KEY',
        )
        paths = [
            ROOT / 'fleet/plane/compose.yaml',
            ROOT / 'fleet/plane/chart/templates/runtime.yaml',
            ROOT / 'fleet/plane/README.md',
            ROOT / 'scripts/qualify_plane_runtime.py',
            ROOT / 'scripts/check_published_deployment.sh',
        ]
        for path in paths:
            text = path.read_text()
            for token in forbidden:
                self.assertNotIn(token, text, msg=f'{token} still present in {path.relative_to(ROOT)}')
        if shutil.which('helm'):
            rendered = subprocess.check_output(
                [
                    'helm', 'template', 'plane-test', str(ROOT / 'fleet/plane/chart'),
                    '--set', 'existingSecret=plane-test',
                ],
                text=True,
            )
            for token in forbidden:
                self.assertNotIn(token, rendered)


if __name__ == '__main__':
    unittest.main()
