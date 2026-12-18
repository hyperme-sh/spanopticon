from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import yaml
from deployment import bundle as b
from deployment.generate import chart_bytes
from deployment.qualify import PORTAL_IMAGE, inputs, assemble_input, qualify
from deployment.publish import admitted,QUALIFIER
from scripts.qualify_fleet import main as qualification_command
from runtime_fixture import runtime_fixture,ASSURANCE

MANIFEST_DIGEST = 'sha256:' + 'a' * 64


class QualifyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/'inputs';self.source.mkdir()
        self.fixture,self.compose,self.items=runtime_fixture(self.root/'fixture')
        self.declaration={'schema':1,'components':self.fixture.bundle['components'],'assurance':ASSURANCE}
        self.declaration['components']['api']['image_digest'] = MANIFEST_DIGEST
        (self.source/'test.json').write_text(json.dumps(self.declaration))
        for key,name in [('compose','compose.json'),('helm','chart.tgz')]:
            (self.source/name).write_bytes(self.fixture.path(self.fixture.bundle['deployment_assets'][key]).read_bytes())
        self.env={'GITHUB_REPOSITORY':'hyperme-sh/spanopticon','GITHUB_REF':'refs/heads/main',
                  'GITHUB_EVENT_NAME':'push','GITHUB_WORKFLOW_REF':QUALIFIER,'GITHUB_SHA':'a'*40,
                  'GITHUB_RUN_ID':'7','GITHUB_RUN_ATTEMPT':'1',
                  'FLEET_TEST_CREDENTIALS':json.dumps({'verification-test-client':'synthetic-secret'})}
        self.output=self.root/'out';self.calls=[];self.applies=[]
        for item in self.items:item['metadata']['namespace']='fleet-validation'
        self.render=patch('deployment.qualify.command',return_value=json.dumps({'kind':'List','items':self.items}).encode())
        self.helm_template=self.render.start();self.addCleanup(self.render.stop)
    def execute(self,args):
        self.calls.append(args)
        if 'pull' in args:
            return f'Digest: {MANIFEST_DIGEST}\n'.encode()
        if 'exec' in args:
            return self.portal_html

    def add_portal_component(self, repo=PORTAL_IMAGE):
        image=repo+':latest'
        portal={'image':image,'version':'0.1.0','source_revision':'1'*40,'image_digest':MANIFEST_DIGEST}
        self.declaration['components']['portal']=portal
        self.compose['services']['portal']={'image':image,'healthcheck':{'test':['CMD','node','--version']}}
        item=deepcopy(next(item for item in self.items if item['kind']=='Deployment'))
        item['metadata']['name']='portal'
        container=item['spec']['template']['spec']['containers'][0]
        container.update(name='portal', image=image, env=[])
        self.items.append(item)
        self.helm_template.return_value=json.dumps({'kind':'List','items':self.items}).encode()
        (self.source/'test.json').write_text(json.dumps(self.declaration))
        (self.source/'compose.json').write_text(json.dumps(self.compose))
        (self.source/'chart.tgz').write_bytes(chart_bytes('0.24.0-test.7',self.items))
        self.portal_html=('<footer><p>Version <!-- -->0.1.0 &middot; Build 111111111111</p>'
                          '<p>Spanopticon bundle <!-- -->0.24.0-test.7</p></footer>').encode()
    def apply(self,layout,engine,name,assurance,output,**kwargs):
        self.applies.append((engine,name,kwargs))
        output.mkdir()
        if engine=='compose':(output/'compose.resolved.json').write_text('{}')
        variable='SPANOPTICON_SECRET_VERIFICATION_TEST_CLIENT_FILE'
        self.assertEqual(Path(os.environ[variable]).read_text(),'synthetic-secret')
        lock=json.loads((layout/'deployment.lock.json').read_text())
        return {'schema':1,'channel':'latest','engine':engine,'name':name,'context':kwargs['context'],
                'bundle_reference':lock['bundle_reference'],'candidate':lock['candidate'],
                'images':{n:c['image'] for n,c in lock['components'].items()},
                'result':'tool-wait-succeeded','rendered_sha256':'d'*64,
                'assurance_config_sha256':'e'*64,'observation_sha256':'f'*64}
    def run_qualification(self):
        return qualify(self.source,self.output,self.env,kube_context='kind-spanopticon-fleet-test',apply=self.apply,execute=self.execute)
    def test_binds_same_bytes_and_both_engines_then_cleans_without_volume_deletion(self):
        record=self.run_qualification()
        self.assertEqual([e for e,_,_ in self.applies],['compose','helm','helm'])
        self.assertTrue(all(options['preloaded_images'] for _, _, options in self.applies))
        image = self.declaration['components']['api']['image']
        self.assertEqual(self.calls[:2], [
            ['docker', '--context', 'default', 'pull', image],
            ['kind', 'load', 'docker-image', image, '--name', 'spanopticon-fleet-test'],
        ])
        self.assertIn('namespace', self.calls[2])
        self.assertEqual(admitted(self.output,self.env)['bundle_reference'],record['bundle_reference'])
        self.assertTrue(any(c[-1]=='down' for c in self.calls));self.assertFalse(any('-v' in c for c in self.calls))
        self.assertTrue(any('delete' in c and 'namespace' in c for c in self.calls))
        self.assertNotIn('SPANOPTICON_SECRET_VERIFICATION_TEST_CLIENT_FILE',os.environ)
        for path in self.output.rglob('*'):
            if path.is_file():self.assertNotIn(b'synthetic-secret',path.read_bytes())
    def test_portal_footer_checked_in_both_engines_and_after_helm_upgrade(self):
        self.add_portal_component()
        self.run_qualification()
        probes=[args for args in self.calls if 'exec' in args]
        self.assertEqual([args[0] for args in probes],['docker','kubectl','kubectl'])
        self.assertIn('portal',probes[0])
        self.assertTrue(all('deployment/portal' in args for args in probes[1:]))

    def test_incorrect_portal_bundle_tag_prevents_publication(self):
        self.add_portal_component()
        self.portal_html=self.portal_html.replace(b'0.24.0-test.7', b'0.24.0-test.6')
        with self.assertRaisesRegex(ValueError,'exact bundle tag'):
            self.run_qualification()
        self.assertFalse((self.output/'qualification.json').exists())
        self.assertEqual([e for e,_,_ in self.applies],['compose'])
        self.assertTrue(any(args[-1]=='down' for args in self.calls))

    def test_portal_image_must_use_the_owner_repository(self):
        self.add_portal_component('ghcr.io/example/other')
        with self.assertRaisesRegex(ValueError,'Unexpected Portal owner image repository'):
            self.run_qualification()
        self.assertFalse(self.calls)

    def test_failure_never_emits_success_and_cleans_both_engines(self):
        normal=self.apply
        def fail(*args,**kwargs):
            if args[1]=='helm':raise ValueError('fixture failed')
            return normal(*args,**kwargs)
        with self.assertRaises(ValueError):qualify(self.source,self.output,self.env,kube_context='kind-spanopticon-fleet-test',apply=fail,execute=self.execute)
        self.assertFalse((self.output/'qualification.json').exists())
        self.assertTrue(any(c[-1]=='down' for c in self.calls))
        self.assertTrue(any('delete' in c for c in self.calls))
    def test_failed_cleanup_never_emits_success_or_leaves_secret_environment(self):
        def fail(args):
            if args[-1]=='down':raise ValueError('cleanup failed')
            return self.execute(args)
        with self.assertRaises(ValueError):qualify(self.source,self.output,self.env,kube_context='kind-spanopticon-fleet-test',apply=self.apply,execute=fail)
        self.assertFalse((self.output/'qualification.json').exists())
        self.assertTrue(any('delete' in c for c in self.calls))
        self.assertNotIn('SPANOPTICON_SECRET_VERIFICATION_TEST_CLIENT_FILE',os.environ)
    def test_missing_or_extra_credentials_prevent_runtime_calls(self):
        self.env['FLEET_TEST_CREDENTIALS']='{}'
        with self.assertRaises(ValueError):self.run_qualification()
        self.assertFalse(self.calls);self.assertFalse(self.applies)
    def test_independently_versioned_plane_and_gateway_use_semver_only(self):
        from deployment.qualify import qualification_image_digests

        for repository in ('ghcr.io/hyperme-sh/plane/core', 'ghcr.io/hyperme-sh/hypermesh-gateway/runtime'):
            with self.subTest(repository=repository):
                component = {'image': repository + ':v0.2.4', 'version': '0.2.4', 'source_revision': '1' * 40}
                self.assertEqual(qualification_image_digests({'service': component}), {component['image']: None})
                with self.assertRaisesRegex(ValueError, 'resolve image digests at pull time'):
                    qualification_image_digests({'service': {**component, 'image_digest': MANIFEST_DIGEST}})
                with self.assertRaisesRegex(ValueError, 'explicit semver tag'):
                    qualification_image_digests({'service': {**component, 'image': repository + ':latest'}})

    def test_missing_reviewed_digest_prevents_pulls_and_credential_mounts(self):
        del self.declaration['components']['api']['image_digest']
        (self.source/'test.json').write_text(json.dumps(self.declaration))
        with self.assertRaisesRegex(ValueError, 'reviewed qualification image digest required'):
            self.run_qualification()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.applies, [])

    def test_tag_mismatch_stops_before_loading_images_or_creating_credentials(self):
        def execute(args):
            self.calls.append(args)
            return f'Digest: sha256:{"b" * 64}\n'.encode()

        with self.assertRaisesRegex(ValueError, 'pulled manifest digest differs'):
            qualify(self.source, self.output, self.env, kube_context='kind-spanopticon-fleet-test',
                    apply=self.apply, execute=execute)
        self.assertEqual(len(self.calls), 1)
        self.assertIn('pull', self.calls[0])
        self.assertEqual(self.applies, [])
    def test_untrusted_event_or_context_fails_before_any_runtime_or_output(self):
        for changes,context in [({'GITHUB_EVENT_NAME':'pull_request'},'kind-spanopticon-fleet-test'),({},'production')]:
            with self.assertRaises(ValueError):qualify(self.source,self.output,{**self.env,**changes},kube_context=context,apply=self.apply,execute=self.execute)
        self.assertFalse(self.output.exists());self.assertFalse(self.calls)
    def test_asset_validation_rejects_image_substitution_before_runtime(self):
        self.compose['services']['api']['image']='ghcr.io/example/other@sha256:'+'a'*64
        (self.source/'compose.json').write_text(json.dumps(self.compose))
        with self.assertRaises(ValueError):self.run_qualification()
        self.assertFalse(self.calls)
    def test_validate_only_needs_no_credentials_and_creates_no_qualification(self):
        declaration,reference=assemble_input(self.source,self.output,self.env)
        self.assertEqual(declaration,self.declaration)
        self.assertEqual(b.verify(self.output,reference)['candidate'],'0.24.0-test.7')
        self.assertFalse((self.output/'qualification.json').exists());self.assertFalse(self.calls)

    def test_runtime_command_uses_only_the_runner_bundle_directory(self):
        context = 'kind-spanopticon-fleet-test'
        args = ['--kube-context', context]
        expected = self.root / 'fleet-test-bundle'
        with (patch.dict(os.environ, RUNNER_TEMP=str(self.root), FLEET_VALIDATION_INPUTS=str(self.output)),
              patch('scripts.qualify_fleet.FLEET_INPUTS', self.source), patch('scripts.qualify_fleet.qualify') as run):
            for flag in ('--inputs', '--output'):
                with patch('sys.stderr'), self.assertRaises(SystemExit):
                    qualification_command([*args, flag, str(self.output)])
            run.assert_not_called()
            with patch('sys.stdout'):
                qualification_command(args)
                qualification_command([*args, '--inputs', str(self.source), '--output', str(expected)])
            self.assertEqual(run.call_count, 2)
            run.assert_called_with(self.source, expected, kube_context=context)

    def test_validation_command_uses_configured_paths(self):
        environment = {'FLEET_VALIDATION_INPUTS': str(self.source), 'FLEET_VALIDATION_OUTPUT': str(self.output)}
        with (patch.dict(os.environ, environment, clear=True), patch('scripts.qualify_fleet.assemble_input') as assemble,
              patch('sys.stderr'), patch('sys.stdout')):
            for flag in ('--inputs', '--output'):
                with self.assertRaises(SystemExit):
                    qualification_command(['--validate-only', flag, str(self.root / 'other')])
            assemble.assert_not_called()
            qualification_command(['--validate-only'])
            assemble.assert_called_once_with(self.source, self.output, os.environ)

    def test_fleet_inventory_refuses_a_symlinked_input(self):
        destination = (self.source / 'test.json').rename(self.root / 'other.json')
        (self.source / 'test.json').symlink_to(destination)
        with self.assertRaises(OSError):
            inputs(self.source)

    def test_missing_inventory_is_not_a_fixture_fallback(self):
        (self.source/'test.json').unlink()
        with self.assertRaises(FileNotFoundError):inputs(self.source)
    def test_optional_fleet_checks_have_no_pr_secrets_or_publication(self):
        root=Path(__file__).resolve().parents[1]
        workflow=yaml.load((root/'.github/workflows/qualify-fleet.yml').read_text(),Loader=yaml.BaseLoader)
        jobs=workflow['jobs']
        self.assertIn("github.event_name == 'push'",jobs['qualify']['if'])
        self.assertNotIn('secrets.',json.dumps(jobs['validate']))
        self.assertNotIn('publish', jobs)
        for name,job in jobs.items():self.assertNotIn('environment',job)
        self.assertIn('No fleet checks ran',json.dumps(jobs['inventory']))


if __name__=='__main__':unittest.main()
