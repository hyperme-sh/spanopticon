"""Protocol vectors only; no services, hosts, database or provider are contacted."""
import json
from pathlib import Path
import tempfile
import unittest
from startup.contract import InvalidBinding, fingerprint, binding_fingerprint, validate
from startup.nightly import CASES, load_fixture, qualify, require_schedule

ROOT=Path(__file__).resolve().parents[1]


class NightlyProtocolTests(unittest.TestCase):
    def test_test_owner_requires_p384_without_changing_entra(self):
        config = json.loads((ROOT / "startup/fixtures/mapping.json").read_text())
        binding = config["binding"]
        legacy = binding["sea_public_key"]
        # Public fixture from controlplane-identity #72.
        public = "qofKIr6LBTeOscce8yCtdG4dO2KLp5uYWfdB4IJUKjhVAvJdv1UpbDpUXjhydgq3.NhfeSpYmLG9dnpi_kpLcKfj0Hb0omhR86doxE7XwuMAKYLHOHX6BnXpDHXyQ6g5f"
        validate(config)
        binding["sea_public_key"] = public
        with self.assertRaises(InvalidBinding):
            binding_fingerprint(binding)

        del binding["entra"]
        binding.update(version=2, oidc=dict(
            issuer="https://auth.test.hyperme.sh/realms/startup-nightly",
            broker="startup-nightly", subject="96259cb6-a67f-5d78-83ec-8f1cabc0eb44",
            broker_subject="994162c8-c946-59c5-8850-004b0dbe6e18"))
        binding["keycloak_admin"]["realm"] = "controlplane"
        config["owner"].update(network_id="hyperme.sh",
                               profile=dict(email="owner@startup-nightly.invalid"),
                               broker=dict(issuer="https://auth.test.hyperme.sh/realms/controlplane",
                                           audience="controlplane-frontend"))
        config["binding_sha256"] = binding_fingerprint(binding)
        self.assertEqual(validate(config), config)
        for invalid in (legacy, "A" * 64 + "." + "A" * 64, public + "="):
            binding["sea_public_key"] = invalid
            with self.assertRaises(InvalidBinding):
                binding_fingerprint(binding)

    def test_fixture_matches_the_exact_file_staged_for_the_suite(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            fixture_dir = root / 'startup-owner-fixture'
            fixture_dir.mkdir(mode=0o700)
            identity = fixture_dir / 'fixture.json'
            consumers = fixture_dir / 'consumers.json'
            for path in (identity, consumers):
                path.write_text(json.dumps({'file': path.name}))
                path.chmod(0o600)
            environment = {'TMPDIR': str(root)}
            self.assertEqual(load_fixture('identity', identity, environment), {'file': 'fixture.json'})
            self.assertEqual(load_fixture('consumers', consumers, environment), {'file': 'consumers.json'})
            with self.assertRaisesRegex(ValueError, 'staged by the nightly workflow'):
                load_fixture('identity', consumers, environment)

    def test_full_protocol_and_cross_org_denials(self):
        config=json.loads((ROOT/'startup/fixtures/mapping.json').read_text())
        config['binding']['organizations']['fyberlabs']['tenant_id']='00000000-0000-4000-8000-000000008888'
        config['binding_sha256']=binding_fingerprint(config['binding'])
        orgs=[{'slug':s,'id':o['organization_id'],'tenant_id':o['tenant_id'],'roles':o['roles']} for s,o in sorted(config['binding']['organizations'].items())]
        stamp=fingerprint(config);calls=[]
        def owners(step,c,prior):
            calls.append(step)
            return {'status':'bound' if step=='auth' else 'reconciled','person_id':'person','mapping_sha256':stamp}
        def request(url,token,body=None,headers=None):
            if url.endswith('/identity'):return 200,{'status':'resolved','person_id':'person','mapping_sha256':stamp,'binding_sha256':config['binding_sha256'],
                'sea_public_key':config['binding']['sea_public_key'],'organizations':orgs,'permissions':[]}
            if url.endswith('/scoped-session'):
                if body['organization_id'] not in {o['id'] for o in orgs}:return 403,{}
                self.assertEqual(body['tenant_id'],next(o['tenant_id'] for o in orgs if o['id']==body['organization_id']))
                return 200,{'access_token':body['organization_id']}
            if body['organization_id']!=token:return 403,{}
            self.assertEqual(body['tenant_id'],next(o['tenant_id'] for o in orgs if o['id']==token))
            self.assertEqual(headers['X-Tenant-ID'],body['tenant_id'])
            return 200,{'allowed':True}
        with tempfile.TemporaryDirectory() as directory:
            got=list(qualify(config,{'STARTUP_AUTH_URL':'https://auth.example.invalid','STARTUP_USER_URL':'https://user.example.invalid'},
                directory,'broker','00000000-0000-4000-8000-000000009999',owners=owners,request=request))
        self.assertEqual(got,list(CASES));self.assertEqual(calls[:4],['user','auth','user','auth'])
    def test_execution_requires_scheduled_main(self):
        for env in ({},{'GITHUB_ACTIONS':'true','GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_REPOSITORY':'FyberLabs/infra','GITHUB_REF':'refs/heads/main'}):
            with self.assertRaises(ValueError):require_schedule(env)
        ephemeral={'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'hyperme-sh/spanopticon','GITHUB_REF':'refs/heads/main','NIGHTLY_MODE':'ephemeral','NIGHTLY_SUITE':'startup-identity'}
        require_schedule(ephemeral)
