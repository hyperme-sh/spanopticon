import copy
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from startup.bootstrap import stage
from startup.command import Owners,endpoint,main
from startup.contract import fingerprint

ROOT=Path(__file__).resolve().parents[1]


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/'source';self.source.mkdir()
        self.config=json.loads((ROOT/'startup/fixtures/mapping.json').read_text())
        (self.source/'mapping.json').write_text(json.dumps(self.config))
        for name in ('user','auth','acl','keycloak'):(self.source/(name+'.token')).write_text(name+'-private')
        self.env=stage(self.source,self.root/'private')
        self.env.update({name:'https://'+name.lower()+'.example.invalid' for name in ('STARTUP_USER_URL','STARTUP_AUTH_URL','STARTUP_ACL_URL','KEYCLOAK_INTERNAL_URL')})
        self.tool=self.root/'owner.py';self.tool.write_text('# owner artifact')
        self.env['STARTUP_KEYCLOAK_TOOL']=str(self.tool)
    def test_private_staging_and_invalid_configuration_before_writes(self):
        self.assertEqual((self.root/'private/mapping.json').stat().st_mode&0o777,0o600)
        (self.source/'mapping.json').write_text('{}')
        with self.assertRaises(ValueError):stage(self.source,self.root/'bad')
        self.assertFalse((self.root/'bad').exists())
    def test_duplicate_credentials_and_unverified_urls_refuse_before_calls(self):
        (self.root/'private/auth.token').write_text('user-private')
        with self.assertRaises(ValueError):Owners(self.env,self.root/'private/mapping.json')
        for url in ('http://service.internal','https://user:secret@example.invalid','https://host.invalid?token=secret','https://host.invalid:abc','https://host.invalid:70000'):
            with self.subTest(url=url),self.assertRaises(ValueError):endpoint(url)
    def test_http_uses_only_selected_owner_credential_and_mapping(self):
        calls=[]
        class Opener:
            def open(inner,request,timeout):calls.append(request);return io.BytesIO(b'{"status":"ok"}')
        owner=Owners(self.env,self.root/'private/mapping.json',opener=Opener())
        owner('auth',self.config,{})
        self.assertEqual(calls[0].headers['Authorization'],'Bearer auth-private')
        self.assertEqual(json.loads(calls[0].data),{'mapping_sha256':fingerprint(self.config)})
    def test_synthetic_owner_uses_only_private_transport_and_its_own_token(self):
        routed = self.root / 'transport.py'
        routed.touch()
        scope = {'INFRA_CI_RUN': '123-1-startup-identity',
                 'STARTUP_OWNER_GENERATION': 'a' * 64, 'PATH': '/usr/bin'}
        self.env.update(scope, STARTUP_OWNER_TRANSPORT=str(routed), GH_TOKEN='workflow-only')
        config = self.config | {'binding': self.config['binding'] | {'version': 2}}
        calls = []

        def execute(argv, **kwargs):
            calls.append(argv)
            self.assertEqual(argv[1:], ['-I', str(routed), 'acl'])
            self.assertEqual(json.loads(kwargs['input']), {'mapping_sha256': 's' * 64, 'token': 'acl-private'})
            self.assertEqual(kwargs['env'], scope)
            return SimpleNamespace(returncode=0, stdout='{"status":"reconciled"}')

        with patch('startup.command.fingerprint', return_value='s' * 64):
            owner = Owners(self.env, self.root / 'private/mapping.json', opener=object(), execute=execute)
            self.assertEqual(owner('acl', config, {}), {'status': 'reconciled'})
            with self.assertRaises(ValueError):
                owner('acl', self.config, {})
        self.assertEqual(len(calls), 1)

    def test_keycloak_gets_private_snapshot_and_no_peer_credentials(self):
        calls=[]
        def execute(command,**kwargs):
            calls.append(kwargs)
            self.assertEqual(json.loads(Path(command[command.index('--config')+1]).read_text()),self.config)
            self.assertNotIn('STARTUP_USER_TOKEN_FILE',kwargs['env'])
            self.assertNotIn('STARTUP_AUTH_TOKEN_FILE',kwargs['env'])
            self.assertEqual(Path(command[command.index('--bound-person')+1]).stat().st_mode&0o777,0o600)
            return SimpleNamespace(returncode=0,stdout='{"status":"reconciled"}')
        owner=Owners(self.env,self.root/'private/mapping.json',execute=execute)
        (self.root/'private/mapping.json').write_text('{}')
        owner('keycloak',self.config,{'auth':{'person_id':'one'},'acl':{'person_id':'one'}})
        self.assertEqual(len(calls),1)
    def test_disabled_command_does_not_create_state(self):
        with patch.dict(os.environ,{},clear=True),patch('sys.stderr',io.StringIO()):
            self.assertEqual(main(['--config',str(self.source/'mapping.json'),'--state-dir',str(self.root/'absent')]),1)
        self.assertFalse((self.root/'absent').exists())

    def test_command_paths_are_selected_by_deployment(self):
        config_path = self.root / 'private/mapping.json'
        state_path = self.root / 'state'
        environment = dict(self.env, STARTUP_IDENTITY_ENABLED='1',
                           STARTUP_IDENTITY_CONFIG_FILE=str(config_path),
                           STARTUP_STATE_DIRECTORY=str(state_path))
        with patch('startup.command.load') as load, patch('sys.stderr', io.StringIO()):
            for flag, other in (('--config', self.source / 'mapping.json'),
                                ('--state-dir', self.root / 'other')):
                with self.subTest(flag=flag):
                    self.assertEqual(main([flag, str(other)], environment=environment), 1)
            load.assert_not_called()
        self.assertFalse(state_path.exists())
        self.assertFalse((self.root / 'other').exists())

        with patch('startup.command.run', return_value={'status': 'reconciled'}) as run, patch('sys.stdout', io.StringIO()):
            self.assertEqual(main([], environment=environment), 0)
            self.assertEqual(main(['--config', str(config_path), '--state-dir', str(state_path)], environment=environment), 0)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[:2], (self.config, state_path))
    def test_templates_contain_no_binding_identifiers_or_secrets(self):
        rendered='\n'.join((ROOT/'startup'/name).read_text() for name in ('compose.yaml','deployment.env.example','Dockerfile'))
        for value in (self.config['binding']['sea_public_key'],self.config['binding']['entra']['tenant_id'],self.config['owner']['profile']['email'],'user-private'):
            self.assertNotIn(value,rendered)
        self.assertIn('STARTUP_IDENTITY_ENABLED:-0',rendered)
    def test_shared_contract_bytes(self):
        source=json.loads((ROOT/'startup/contract_source.json').read_text())
        self.assertEqual(hashlib.sha256((ROOT/'startup/contract.py').read_bytes()).hexdigest(),source['sha256'])

    def test_bootstrap_uses_invocation_private_staging(self):
        from startup.bootstrap import main as bootstrap
        states=[]
        def invoke(argv, *, environment):
            self.assertEqual(argv, [])
            path=Path(environment['STARTUP_IDENTITY_CONFIG_FILE']);states.append(path)
            self.assertEqual(environment['STARTUP_STATE_DIRECTORY'], str(self.root / 'state/steps'))
            self.assertEqual(path.parent.stat().st_mode&0o777,0o700)
            return 0
        args=['bootstrap','--input-dir',str(self.source),'--state-dir',str(self.root/'state')]
        environment = {'STARTUP_IDENTITY_ENABLED': '1', 'STARTUP_INPUT_DIRECTORY': str(self.source),
                       'STARTUP_STATE_DIRECTORY': str(self.root / 'state')}
        with patch.dict(os.environ, environment, clear=True), patch('sys.argv', args), patch('startup.bootstrap.reconcile', invoke):
            self.assertEqual(bootstrap(),0);self.assertEqual(bootstrap(),0)
            self.assertNotIn('STARTUP_IDENTITY_CONFIG_FILE', os.environ)
        self.assertNotEqual(states[0],states[1])
        self.assertTrue(all(not path.exists() for path in states))

    def test_scheduled_owner_refusals_never_retry_over_http(self):
        from unittest.mock import Mock
        from scripts.startup_nightly import owner_transport
        from startup.nightly import fixture_environment

        mapping = str(self.root / "private/mapping.json")
        staged = dict(self.env, STARTUP_IDENTITY_CONFIG_FILE=mapping)
        workflow = {name: staged.pop(name) for name in ("STARTUP_KEYCLOAK_TOOL", "KEYCLOAK_INTERNAL_URL")}
        workflow.update(CI_SCHEDULER_LANE=owner_transport.LANE, TMPDIR=str(self.root),
                        TEST_SSH_KEY="fixture", STACKS_TEST_SSH_TARGET="guest",
                        STACKS_TEST_JUMP_HOST="jump", STACKS_TEST_KNOWN_HOSTS="pins")
        config = {"binding": {"version": 2, "oidc": {"broker_subject": "person"}},
                  "owner": {"tenant_id": "tenant"}}
        for step, value in (("user", "a"), ("auth", "b"), ("acl", "c")):
            Path(staged[f"STARTUP_{step.upper()}_TOKEN_FILE"]).write_text(value * 64)
        for suite in ("startup-identity", "startup-consumers"):
            env = fixture_environment(dict(workflow, NIGHTLY_SUITE=suite), {"environment": staged})
            opener, execute = Mock(), Mock()
            with patch.object(owner_transport, "require_vpn_dispatch") as guard:
                owners = Owners(env, mapping, opener=opener, execute=execute)
                guard.assert_called_once_with(env, lane=owner_transport.LANE,
                                              workflow_key=owner_transport.WORKFLOW_KEY)
            for step in ("user", "auth", "acl"):
                with self.subTest(suite=suite, owner=step), patch(
                    "startup.command.fingerprint", return_value="d" * 64
                ), patch.object(owner_transport, "remote_probe", side_effect=TimeoutError) as probe:
                    with self.assertRaises(TimeoutError):
                        owners(step, config, {})
                    self.assertEqual(probe.call_count, 1)
                    self.assertEqual(probe.call_args.args[1], "startup-" + step)
            opener.open.assert_not_called()
            execute.assert_not_called()
