import copy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from deployment.payment import FLAGS, main, render


class PaymentDeployment(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(Path(__file__).with_name('payment-owner-plan.json').read_text())

    def test_settings_and_secrets_match_all_three_targets(self):
        compose, resources, bindings = render(self.plan)
        owners = {**self.plan['apps'], 'payment-worker': self.plan['workers']['payment'],
                  **self.plan['payment_events']['relays']}
        deployments = {x['metadata']['name']: x for x in resources if x['kind'] == 'Deployment'}
        for role, spec in owners.items():
            service = compose['services'][role]
            container = deployments[role]['spec']['template']['spec']['containers'][0]
            kube_env = {v['name']: v for v in container['env']}
            self.assertEqual(set(spec['env']), set(service['environment']))
            self.assertEqual(set(spec['env']), set(kube_env))
            self.assertNotIn('ports', service)
            for key, setting in spec['env'].items():
                if 'value' in setting:
                    self.assertEqual(setting['value'], kube_env[key]['value'])
                    self.assertEqual(setting['value'], service['environment'][key])
                else:
                    alias = kube_env[key]['valueFrom']['secretKeyRef']['name']
                    self.assertEqual(spec['secrets'][setting['secret_name']]['key_vault_secret_id'],
                                     bindings['secrets'][alias]['key_vault_secret_id'])
            if 'command' in spec:
                self.assertEqual(spec['command'], container['command'])
                self.assertEqual(spec.get('args', []), service['command'])
        self.assertEqual(self.plan['payment_events']['receiver_maps'], bindings['receiver_maps'])

    def test_refuses_each_billing_switch(self):
        for owner in [self.plan['apps']['payment'], self.plan['workers']['payment']]:
            for flag in FLAGS:
                owner['env'][flag]['value'] = 'true'
                with self.assertRaisesRegex(ValueError, 'billing'):
                    render(self.plan)
                owner['env'][flag]['value'] = 'false'

    def test_refuses_activation_and_missing_relay(self):
        self.plan['active'] = True
        with self.assertRaises(ValueError): render(self.plan)
        self.plan['active'] = False
        del self.plan['payment_events']['relays']['payment-paid-relay']
        with self.assertRaises(ValueError): render(self.plan)

    def test_file_targets_and_no_stripe_key_in_relays(self):
        compose, resources, bindings = render(self.plan)
        for role, spec in self.plan['payment_events']['relays'].items():
            service = compose['services'][role]
            self.assertEqual({x['target'] for x in service['secrets']},
                             {x['mount_path'] + '/' + x['filename'] for x in spec['secret_files'].values()})
            self.assertFalse(any('stripe' in x['source'] for x in service['secrets']))
        self.assertEqual({'payment', 'plane', 'user'},
                         {x['metadata']['name'] for x in resources if x['kind'] == 'Service'})

    def test_compose_does_not_interpolate_literal_settings(self):
        self.plan['apps']['payment']['env']['EXAMPLE'] = {'value': '${SECRET}'}
        compose, _, _ = render(self.plan)
        self.assertEqual('$${SECRET}', compose['services']['payment']['environment']['EXAMPLE'])

    def test_each_role_has_its_own_scratch_mount(self):
        compose, items, _ = render(self.plan)
        deployments = [item for item in items if item['kind'] == 'Deployment']
        self.assertEqual({item['metadata']['name'] for item in deployments}, set(compose['services']))
        for item in deployments:
            role = item['metadata']['name']
            with self.subTest(role=role):
                service = compose['services'][role]
                self.assertEqual(service['user'], '65532:65532')
                self.assertEqual(service['tmpfs'], ['/tmp:rw,nosuid,noexec,nodev,size=33554432,mode=0700,uid=65532,gid=65532'])
                pod = item['spec']['template']['spec']
                container, = pod['containers']
                self.assertEqual(container['securityContext']['runAsUser'], 65532)
                self.assertTrue(container['securityContext']['readOnlyRootFilesystem'])
                self.assertNotIn('initContainers', pod)
                self.assertNotIn('ephemeralContainers', pod)
                self.assertEqual([mount for mount in container['volumeMounts'] if mount['mountPath'] == '/tmp'],
                                 [{'name': 'tmp', 'mountPath': '/tmp'}])
                self.assertEqual([volume for volume in pod['volumes'] if volume['name'] == 'tmp'],
                                 [{'name': 'tmp', 'emptyDir': {'medium': 'Memory', 'sizeLimit': '32Mi'}}])
                self.assertFalse(any('hostPath' in volume for volume in pod['volumes']))

    def test_cli_confines_plan_and_output_to_configured_paths(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan = root / 'owners.json'
            plan.write_text(json.dumps(self.plan))
            output = root / 'nested/payment-output'
            args = ['--chart-version', '1.0.0']
            with patch.dict(os.environ, PAYMENT_PLAN_FILE=str(plan), PAYMENT_RENDER_OUTPUT=str(output)), patch('sys.stderr'):
                for flag in ('--plan', '--output'):
                    with self.subTest(flag=flag), self.assertRaises(SystemExit):
                        main([*args, flag, str(root / 'other')])
                self.assertFalse(output.parent.exists())
                main([*args, '--plan', str(plan), '--output', str(output)])
            self.assertEqual({file.name for file in output.iterdir()}, {'compose.yaml', 'chart.tgz', 'bindings.json'})
            self.assertEqual((output / 'bindings.json').stat().st_mode & 0o777, 0o600)


if __name__ == '__main__': unittest.main()
