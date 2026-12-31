"""Consumer protocol unit vectors: no network, browser, database or services."""
import base64
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from startup import consumer_nightly as target
from startup.contract import fingerprint

ROOT=Path(__file__).resolve().parents[1]


def token(subject,oid,**overrides):
    config=json.loads((ROOT/'startup/fixtures/mapping.json').read_text())
    value={'sub':subject,'entra_tenant_id':'tenant','entra_object_id':oid,'email':config['owner']['profile']['email'],'iss':'issuer','aud':'client'}
    value.update(overrides)
    return 'header.'+base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip('=')+'.signature'


def context():
    c=target.Context.__new__(target.Context)
    c.config=json.loads((ROOT/'startup/fixtures/mapping.json').read_text())
    c.tenant=c.config['owner']['tenant_id'];orgs=list(c.config['binding']['organizations'].values())
    c.targets={'organization_id':orgs[0]['organization_id'],'foreign_tenant_id':'00000000-0000-4000-8000-000000009999',
        'key_id':'00000000-0000-4000-8000-000000009998','key_prefix':'fixture','listing_id':'00000000-0000-4000-8000-000000009997',
        'lease_id':'00000000-0000-4000-8000-000000009996','catalog_id':'declared-model','foreign_catalog_id':'other-model'}
    c.urls={name:'https://'+name+'.invalid' for name in ('keys','marketplace','plane','gateway')}
    c.auth='https://auth.invalid';c.acl='https://acl.invalid';c.env={'KEYCLOAK_INTERNAL_URL':'https://keycloak.invalid'}
    c.person={'person_id':'person','broker_subject':'broker','permissions':[]}
    c.fixture={'foreign_organization_id':'00000000-0000-4000-8000-000000009995'}
    c.broker=token('broker','oid');c.other=token('other','different');c.key='fixture.secret';c.token='selected'
    c.sessions={o['organization_id']:(o['tenant_id'],'selected' if i==0 else 'other-org') for i,o in enumerate(orgs)}
    c.owners=SimpleNamespace(tokens={'keycloak_admin':'admin-only'})
    def request(url,credential,body=None,headers=None):
        if headers and headers.get('X-Tenant-ID')==c.targets['foreign_tenant_id']:return 403,{}
        if url.endswith('/auth/me'):return 200,{'sub':'other'}
        if url.endswith('/auth/startup/identity'):
            return (403,{'detail':'Configured startup identity is not available for this login'}) if credential==c.other else (200,copy.deepcopy(c.person))
        if url.endswith('/acl/enforce'):
            allowed=False
            for platform,enabled in c.config['binding']['platform_admin'].items():
                if body['obj']=='/platform/'+platform and body['act']=='admin':allowed=enabled
            for org in orgs:
                if body['obj']=='/organizations/'+org['organization_id']:allowed=body['act'] in org['roles']
            return 200,{'allow':allowed}
        if 'clientId=realm-management' in url:return 200,[{'id':'management','clientId':'realm-management'}]
        if '/role-mappings/clients/' in url:
            assert credential=='admin-only'
            return 200,[{'name':'realm-admin'}] if c.config['binding']['keycloak_admin']['enabled'] else []
        if url.endswith('/api-keys'):
            return 200,[] if credential=='other-org' else [{'id':c.targets['key_id'],'tenant_id':c.tenant,'organization_id':c.targets['organization_id'],
                'key_prefix':'fixture','revoked_at':None,'purpose':'renter'}]
        if '/marketplace/listings/' in url:return 200,{'id':c.targets['listing_id'],'tenant_id':c.tenant,'seller_id':'person'}
        if url.endswith('/checkout-principal'):return 200,{'tenant_id':c.tenant,'renter_user_id':'person'}
        if url.endswith('/leases'):return 200,[{'id':c.targets['lease_id'],'tenant_id':c.tenant,'renter_user_id':'person','renter_organization_id':c.targets['organization_id'],'catalog_id':c.targets['catalog_id']}]
        if url.endswith('/key-scope-capabilities'):return 200,{'api_key_scope_version':1,'require_key_scope':True}
        if url.endswith('/v1/chat/completions'):
            expected = {c.key: (c.tenant, "declared-model"),
                        "control.secret": (target.CONTROL_TENANT, "other-model")}
            assert expected[credential] == (headers["X-Tenant-ID"], body["model"])
            assert body["stream"] is False and body["max_tokens"] == 32
            return 200, {"object": "chat.completion",
                         "choices": [{"message": {"role": "assistant", "content": "4"}}],
                         "usage": {"prompt_tokens": 8, "completion_tokens": 1, "total_tokens": 9}}
        if url.endswith('/v1/models'):
            if credential == "control.secret":
                if headers["X-Tenant-ID"] != target.CONTROL_TENANT:
                    return 403, {}
                return 200, {"object": "list", "data": [{"id": "other-model"}]}
            if headers["X-Tenant-ID"] == target.CONTROL_TENANT:
                return 403, {}
            assert credential==c.key
            return 200,{'object':'list','data':[{'id':'declared-model'}]}
        raise AssertionError('Unexpected protocol call')
    c.request=request
    return c


class GatewayFixture(unittest.TestCase):
    def gateway_context(self):
        client = context()
        control = tempfile.NamedTemporaryFile()
        self.addCleanup(control.close)
        control.write(b"control.secret")
        control.flush()
        client.fixture["gateway_control_file"] = control.name
        return client


class StartupConsumerContracts(GatewayFixture):
    def test_positive_protocol_vectors(self):
        c=self.gateway_context()
        for name in target.CASES[1:]:
            with self.subTest(name=name):getattr(c,name.replace('-','_'))()

    def test_gateway_requires_real_output_and_consistent_usage_for_both_keys(self):
        from unittest.mock import Mock

        for key in ("fixture.secret", "control.secret"):
            for defect in ("blank", "usage", "http"):
                with self.subTest(key=key, defect=defect):
                    client = self.gateway_context()
                    original = client.request

                    def broken(url, credential, body=None, headers=None):
                        status, reply = original(url, credential, body, headers)
                        if body and credential == key:
                            if defect == "blank":
                                reply["choices"][0]["message"]["content"] = " "
                            elif defect == "usage":
                                reply["usage"]["total_tokens"] = 0
                            else:
                                return 503, {}
                        return status, reply

                    client.request = broken
                    with self.assertRaises(AssertionError):
                        client.gateway_key_scope()

        client = self.gateway_context()
        client.request = Mock(wraps=client.request)
        client.gateway_key_scope()
        calls = [c.args[1] for c in client.request.call_args_list if c.kwargs.get("body")]
        self.assertEqual(calls, [client.key, "control.secret"])

    def test_both_inference_failures_reported_without_private_details(self):
        from contextlib import redirect_stderr
        from io import StringIO

        client = self.gateway_context()
        original = client.request
        calls = []

        def broken(url, credential, body=None, headers=None):
            if body is None:
                return original(url, credential, body, headers)
            calls.append((credential, body["model"]))
            if credential == client.key:
                return 409, {"detail": "private reply"}
            raise TimeoutError("private exception")

        client.request = broken
        output = StringIO()
        with redirect_stderr(output), self.assertRaises(AssertionError):
            client.gateway_key_scope()
        self.assertEqual(calls, [(client.key, client.targets["catalog_id"]),
                                 ("control.secret", client.targets["foreign_catalog_id"])])
        self.assertIn("Gateway completion HTTP 409", output.getvalue())
        for stage in ("gateway-renter-inference", "gateway-control-inference"):
            self.assertIn(stage, output.getvalue())
        for value in ("private", client.key, "control.secret"):
            self.assertNotIn(value, output.getvalue())

    def test_each_consumer_rejects_empty_or_wrong_positive_results(self):
        for name in target.CASES[1:]:
            c=context();c.request=lambda *a,**kw:(200,{})
            with self.subTest(name=name),self.assertRaises((AssertionError,KeyError,TypeError)):
                getattr(c,name.replace('-','_'))()

    def test_wrong_tenant_success_is_not_a_denial(self):
        for name in ('api_key_organization_isolation','marketplace_person_scope','plane_person_scope','gateway_key_scope'):
            c=self.gateway_context();original=c.request
            def leak(url,credential,body=None,headers=None):
                if headers and headers.get('X-Tenant-ID')==c.targets['foreign_tenant_id']:headers={'X-Tenant-ID':c.tenant}
                return original(url,credential,body,headers)
            c.request=leak
            with self.subTest(name=name),self.assertRaises(AssertionError):getattr(c,name)()

    def test_other_organization_key_leak_fails(self):
        c=context();original=c.request
        c.request=lambda u,t,b=None,headers=None:original(u,'selected',b,headers)
        with self.assertRaises(AssertionError):c.api_key_organization_isolation()

    def test_same_email_requires_valid_other_identity_and_exact_refusal(self):
        for status,body in ((401,{}),(403,{'detail':'MFA required'}),(200,{})):
            c=context();original=c.request
            c.request=lambda u,t,b=None,headers=None:(status,body) if u.endswith('/startup/identity') and t==c.other else original(u,t,b,headers)
            with self.assertRaises(AssertionError):c.same_email_refusal()
        c=context();c.other=c.broker
        with self.assertRaises(AssertionError):c.same_email_refusal()

    def test_synthetic_same_email_requires_the_signed_test_claim_and_distinct_subjects(self):
        c = context()
        c.config['binding'].update(version=2, oidc={'broker': 'startup-nightly', 'broker_subject': 'broker'})
        email = 'owner@startup-nightly.invalid'
        c.config['owner']['profile']['email'] = email
        c.broker = token('broker', None, login_provider='startup-nightly', startup_fixture_email=email)
        c.other = token('other', None, login_provider='startup-nightly', startup_fixture_email=email)
        c.same_email_refusal()
        c.other = token('other', None, login_provider='startup-nightly', startup_fixture_email='unrelated@startup-nightly.invalid')
        with self.assertRaises(AssertionError):
            c.same_email_refusal()

    def test_synthetic_grant_observation_never_uses_realm_admin_routes(self):
        c = context()
        c.config['binding'].update(version=2, oidc={'subject': 'upstream'})
        c.env['KEYCLOAK_INTERNAL_URL'] = 'https://auth.test.hyperme.sh'
        c.owners.tokens['keycloak_admin'] = 'scoped-reader'
        original = c.request
        observation = {'schema_version': 1, 'realm': 'controlplane', 'broker_subject': 'broker',
                       'upstream_subject': 'upstream', 'keycloak_admin': False}

        def request(url, credential, body=None, headers=None):
            if url == 'https://auth.test.hyperme.sh/realms/controlplane/startup-nightly-observation':
                self.assertEqual(credential, 'scoped-reader')
                return 200, observation
            self.assertNotIn('/admin/', url)
            return original(url, credential, body, headers)

        c.request = request
        c.independent_grant_boundaries()
        observation['keycloak_admin'] = True
        with self.assertRaises(AssertionError):
            c.independent_grant_boundaries()

    def test_grants_follow_each_independent_boolean(self):
        for keycloak in (False,True):
            for platform in (False,True):
                c=context();c.config['binding']['keycloak_admin']['enabled']=keycloak
                c.config['binding']['platform_admin']={'spanopticon':platform,'hyperme.sh':not platform}
                c.independent_grant_boundaries()

    def test_unrelated_failure_does_not_hide_other_cases(self):
        class Fake:
            def ready(self):pass
            def __getattr__(self,name):
                def check():
                    if name=='same_email_refusal':raise AssertionError()
                return check
        rows=target.execute_cases(Fake())
        self.assertEqual([n for n,s in rows if s=='failed'],['same-email-refusal'])
        self.assertEqual(sum(s=='passed' for _,s in rows),6)
        class Blocked(Fake):
            def ready(self):raise ValueError()
        self.assertTrue(all(s=='blocked' for _,s in target.execute_cases(Blocked())))
        with tempfile.TemporaryDirectory() as d:
            target.report(Path(d),rows)
            from xml.etree import ElementTree as ET
            doc=ET.parse(Path(d)/'startup-consumers.xml')
            self.assertEqual(len(doc.findall('.//failure')),1)

    def test_concurrent_restart_uses_shared_checkpoint_and_actual_lock(self):
        c=context();stamp=fingerprint(c.config)
        c.owners=lambda step,config,prior:{'status':'bound' if step=='auth' else 'reconciled','person_id':'person','mapping_sha256':stamp}
        def execute(argv,**kwargs):
            self.assertEqual(argv[1:], ['-m', 'startup.command'])
            self.assertEqual(kwargs['env']['STARTUP_STATE_DIRECTORY'], str(c.state))
            self.assertEqual(kwargs['env']['STARTUP_IDENTITY_CONFIG_FILE'], 'unit-private-config')
            value=target.run(c.config,c.state,c.owners,validate=target.validate,fingerprint=fingerprint)
            return SimpleNamespace(stdout=json.dumps(value))
        c.execute=execute;c.env['STARTUP_IDENTITY_CONFIG_FILE']='unit-private-config'
        with tempfile.TemporaryDirectory() as d:
            c.state=Path(d);c.concurrent_restart()

    def test_targets_and_schedule_fail_closed(self):
        c=context();target.validate_targets(c.targets,c.config)
        uniform=copy.deepcopy(c.config);uniform['binding']['platform_admin']={'spanopticon':True,'hyperme.sh':True}
        with self.assertRaises(ValueError):target.validate_targets(c.targets,uniform)
        for changed in ({'foreign_tenant_id':c.tenant},{'organization_id':'00000000-0000-4000-8000-000000008888'},{'foreign_catalog_id':'declared-model'}):
            with self.assertRaises(ValueError):target.validate_targets({**c.targets,**changed},c.config)
        with self.assertRaises(ValueError):target.require_schedule({})
        env={'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'hyperme-sh/spanopticon','GITHUB_REF':'refs/heads/main','NIGHTLY_MODE':'ephemeral','NIGHTLY_SUITE':'startup-consumers'}
        target.require_schedule(env)
        for key in env:
            with self.assertRaises(ValueError):target.require_schedule({**env,key:'wrong'})


class StageDiagnostics(GatewayFixture):
    def test_checkout_error_is_redacted_and_propagated(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import Mock

        client = context()
        client.get = Mock(side_effect=ValueError("private"))
        output = StringIO()
        with redirect_stderr(output), self.assertRaises(ValueError):
            client.plane_person_scope()
        self.assertEqual(output.getvalue(), "Startup consumer failed at plane-checkout\n")

    def test_missing_or_shared_control_cannot_qualify(self):
        client = self.gateway_context()
        for key in (b"", client.key.encode(), client.broker.encode()):
            Path(client.fixture["gateway_control_file"]).write_bytes(key)
            with self.assertRaises(AssertionError):
                client.gateway_key_scope()
        del client.fixture["gateway_control_file"]
        with self.assertRaises(AssertionError):
            client.gateway_key_scope()

    def test_both_live_tenants_require_isolated_models_and_exact_denial(self):
        from unittest.mock import Mock
        from contextlib import redirect_stderr
        from io import StringIO

        for ids, reverse, forward, stage in (
            ([], 403, 403, "gateway-control-visible"),
            (["declared-model", "other-model"], 403, 403, "gateway-renter-hidden"),
            (["other-model"], 200, 403, "gateway-control-denial"),
            (["other-model"], 403, 401, "gateway-renter-denial"),
        ):
            client = self.gateway_context()
            client.get = Mock(side_effect=[
                (200, {"api_key_scope_version": 1, "require_key_scope": True}),
                (200, {"object": "list", "data": [{"id": "declared-model"}]}),
                (403, {}),
                (200, {"object": "list", "data": [{"id": model} for model in ids]}),
                (reverse, {}), (forward, {}),
            ])
            output = StringIO()
            with redirect_stderr(output), self.assertRaises(AssertionError):
                client.gateway_key_scope()
            self.assertEqual(output.getvalue().strip(), "Startup consumer failed at " + stage)
            self.assertEqual([call.kwargs for call in client.get.call_args_list[-3:]], [
                dict(token="control.secret", tenant=target.CONTROL_TENANT),
                dict(token="control.secret", tenant=client.tenant),
                dict(token=client.key, tenant=target.CONTROL_TENANT),
            ])

    def test_gateway_catalog_and_tenant_failures_are_independent(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import Mock, call

        for visible, status, failures in (
            ([], 403, ['gateway-selected-visible']),
            (['declared-model'], 200, ['gateway-foreign-denial']),
            (['declared-model', 'other-model'], 403, ['gateway-foreign-hidden']),
            (['other-model'], 401, ['gateway-foreign-denial', 'gateway-foreign-hidden',
                                    'gateway-selected-visible']),
        ):
            with self.subTest(visible=visible, status=status):
                client = self.gateway_context()
                client.get = Mock(side_effect=[
                    (200, {'api_key_scope_version': 1, 'require_key_scope': True}),
                    (200, {'object': 'list', 'data': [{'id': item} for item in visible]}),
                    (status, {'detail': 'private'}),
                    (200, {'object': 'list', 'data': [{'id': 'other-model'}]}),
                    (403, {}), (403, {}),
                ])
                output = StringIO()
                with redirect_stderr(output), self.assertRaises(AssertionError):
                    client.gateway_key_scope()
                self.assertEqual(client.get.call_args_list[2], call(
                    'gateway', '/v1/models', token=client.key, tenant=client.targets['foreign_tenant_id']))
                self.assertEqual(output.getvalue().splitlines(),
                                 ['Startup consumer failed at ' + stage for stage in failures])
