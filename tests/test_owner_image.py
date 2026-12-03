import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import yaml
from deployment import owner_image as image


class OwnerImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.blobs={}
        self.value=dict(schema=1,owner='hypermesh-gateway',source_revision='a'*40,run_id=1,artifact_id=2,
                        artifact_digest='sha256:'+'b'*64,destination='ghcr.io/hyperme-sh/spanopticon-hypermesh-gateway')
        config=self.blob(dict(os='linux',architecture='amd64',config={'Labels':{
            'org.opencontainers.image.source':'https://github.com/hyperme-sh/hypermesh-gateway',
            'org.opencontainers.image.revision':'a'*40}}),image.CONFIG)
        self.value['config_digest']=config['digest']
        self.manifest=dict(schemaVersion=2,config=config,layers=[self.blob({'payload':'layer'},'application/vnd.oci.image.layer.v1.tar')])
        self.write()

    def blob(self,value,media):
        data=json.dumps(value).encode();digest='sha256:'+hashlib.sha256(data).hexdigest()
        self.blobs['blobs/sha256/'+digest.split(':')[1]]=data
        return dict(mediaType=media,digest=digest,size=len(data))

    def write(self,extra=None):
        descriptor=self.blob(self.manifest,image.b.OCI);self.value['manifest_digest']=descriptor['digest']
        members={**self.blobs,'index.json':json.dumps(dict(schemaVersion=2,manifests=[descriptor])).encode(),**(extra or {})}
        self.archive=self.root/'image.tar'
        with tarfile.open(self.archive,'w') as tar:
            for name,data in members.items():
                info=tarfile.TarInfo(name);info.size=len(data);tar.addfile(info,io.BytesIO(data))
        self.value['archive_digest']=image.sha(self.archive)

    def test_real_graph(self):
        receipt=image.verify(self.value,self.archive)
        self.assertEqual(len(receipt['blobs']),3)

    def test_config_as_layer_does_not_qualify_runtime(self):
        original=copy.deepcopy(self.manifest['config'])
        self.manifest['config']=self.blob({'os':'unknown'},image.CONFIG)
        self.manifest['layers'].append(original);self.write()
        with self.assertRaisesRegex(ValueError,'runtime config absent'):image.verify(self.value,self.archive)

    def test_traversal_member_rejected(self):
        self.write({'../outside':b'x'})
        with self.assertRaisesRegex(ValueError,'Unsafe'):image.verify(self.value,self.archive)

    def test_changed_archive_rejected(self):
        with self.archive.open('ab') as stream:stream.write(b'x')
        with self.assertRaisesRegex(ValueError,'archive digest'):image.verify(self.value,self.archive)

    def test_legacy_archive_hashing_and_unpack_use_the_same_open_file(self):
        path = self.root / 'artifact.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.write(self.archive, 'image.tar')
            archive.writestr('image.sha256', self.value['archive_digest'].removeprefix('sha256:') + '\n')
            archive.writestr('image.ref', 'fixture-image')
            archive.writestr('runtime-inputs.json', '{}')
        value = {**self.value, 'artifact_digest': image.sha(path)}
        output = self.root / 'qualified'

        with patch.object(image, 'open', create=True, wraps=open) as opened:
            self.assertEqual(image.unpack(value, path, output), image.verify(value, self.archive))
        self.assertEqual([call.args[0] for call in opened.call_args_list], [path, self.archive])
        self.assertEqual((output / 'image.tar').read_bytes(), self.archive.read_bytes())
        self.assertEqual((output / 'runtime-inputs.json').read_text(), '{}')

    def test_linked_image_input_is_refused(self):
        link = self.root / 'linked.tar'
        link.symlink_to(self.archive)
        with self.assertRaises(OSError):
            image.verify(self.value, link)

    def test_owner_provenance_binds_the_original_repository_id(self):
        repo = {'id': 1439103692, 'full_name': 'hyperme-sh/gateway'}
        run = dict(id=1, head_sha='a'*40, head_branch='main', event='push',
                   path='.github/workflows/package.yml', status='completed', conclusion='success',
                   repository=repo, head_repository=repo)
        artifact = dict(id=2, name='tested-runtime-image', expired=False, digest='sha256:'+'b'*64,
                        workflow_run=dict(id=1, head_sha='a'*40, head_branch='main',
                                          repository_id=repo['id'], head_repository_id=repo['id']))
        image.provenance(self.value, run, artifact)
        with self.assertRaisesRegex(ValueError, 'source repository mismatch'):
            image.provenance(self.value, dict(run, head_repository=dict(repo, id=4)), artifact)

    def test_wrong_destination_rejected(self):
        self.value['destination']='ghcr.io/other/image'
        with self.assertRaisesRegex(ValueError,'destination'):image.pin(self.value)

    def test_private_plane_artifact_rejected(self):
        value={**self.value,'owner':'hypermesh-plane','destination':'ghcr.io/hyperme-sh/spanopticon-hypermesh-plane'}
        repo={'id':4,'full_name':'hyperme-sh/plane'}
        run=dict(id=1,head_sha='a'*40,head_branch='main',event='push',path='.github/workflows/service.yml',status='completed',conclusion='success',repository=repo,head_repository=repo)
        with self.assertRaisesRegex(ValueError,'qualification'):image.provenance(value,run,{})

    def test_publish_refuses_pr_before_commands(self):
        spec=importlib.util.spec_from_file_location('owner_cli',Path(__file__).parents[1]/'scripts/owner_image.py')
        cli=importlib.util.module_from_spec(spec);spec.loader.exec_module(cli)
        with patch.object(cli,'command') as execute:
            with self.assertRaisesRegex(ValueError,'Only the main'):cli.publish(self.value,self.archive,{})
            execute.assert_not_called()

    def test_cli_selects_owner_pins_and_the_job_temporary_directory(self):
        spec = importlib.util.spec_from_file_location('owner_cli', Path(__file__).parents[1] / 'scripts/owner_image.py')
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        owner = 'hypermesh-gateway'
        env = {'RUNNER_TEMP': str(self.root), 'GITHUB_RUN_ID': '27', 'GITHUB_RUN_ATTEMPT': '2'}
        self.assertEqual(cli.read_owner_pin(owner)['owner'], owner)
        self.assertEqual(cli.owner_directory(owner, env), self.root.resolve() / 'owner-image-27-2-hypermesh-gateway')
        with self.assertRaisesRegex(ValueError, 'Invalid owner image job identity'):
            cli.owner_directory(owner, {**env, 'GITHUB_RUN_ID': 'unknown'})

    def test_pinned_oras_missing_manifest_diagnostic(self):
        spec=importlib.util.spec_from_file_location('owner_cli',Path(__file__).parents[1]/'scripts/owner_image.py')
        cli=importlib.util.module_from_spec(spec);spec.loader.exec_module(cli)
        ref='ghcr.io/hyperme-sh/spanopticon-hypermesh-gateway:0.24.0-test.123'
        self.assertTrue(cli.missing_manifest(f'Error response from registry: failed to find "{ref}": {ref}: not found\n',ref))
        for error in ('not found','404 proxy not found','MANIFEST_UNKNOWN','NAME_UNKNOWN',
                      '401 unauthorized','403 forbidden','dial tcp: lookup ghcr.io: no such host',
                      f'Error response from registry: failed to find "{ref}": another: not found'):
            with self.subTest(error=error):self.assertFalse(cli.missing_manifest(error,ref))

    def test_private_owner_token_cannot_read_other_repositories(self):
        spec=importlib.util.spec_from_file_location('owner_cli',Path(__file__).parents[1]/'scripts/owner_image.py')
        cli=importlib.util.module_from_spec(spec);spec.loader.exec_module(cli)
        value={**self.value,'owner':'hypermesh-plane'}
        plane={'id':1439103613,'full_name':'hyperme-sh/plane'}
        cli.owner_token_scope(value,{'total_count':1,'repositories':[plane]})
        for data in ({}, {'total_count':2,'repositories':[plane]},
                     {'total_count':1,'repositories':[{'full_name':'hyperme-sh/other'}]},
                     {'total_count':1,'repositories':[dict(plane, id=4)]},
                     {'total_count':1,'repositories':[plane,plane]}):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError,'scoped only'):
                cli.owner_token_scope(value,data)

    def test_large_image_artifacts_do_not_fill_actions_storage(self):
        root=Path(__file__).resolve().parents[1]
        uploads=[]
        for path in sorted((root/'.github/workflows').glob('*.yml')):
            workflow=yaml.load(path.read_text(),Loader=yaml.BaseLoader)
            for job in (workflow.get('jobs') or {}).values():
                for step in job.get('steps') or []:
                    if str(step.get('uses','')).startswith('actions/upload-artifact@'):
                        uploads.append(step)
        large={'fleet-test-bundle-${{ github.run_attempt }}'}
        small={'fleet-test-publication-${{ github.run_attempt }}',
               'published-test-deployment-${{ matrix.engine }}'}
        seen=set()
        for step in uploads:
            name=step['with']['name'];seen.add(name)
            if name in large:
                self.assertEqual(step['with']['retention-days'],'1',name)
            else:
                self.assertIn(name,small,name)
                self.assertEqual(step['with']['retention-days'],'90',name)
        self.assertEqual(seen,large|small)
        workflow=yaml.load((root/'.github/workflows/owner-image.yml').read_text(),Loader=yaml.BaseLoader)
        self.assertIn("github.ref == 'refs/heads/main'",workflow['jobs']['publish']['if'])
        for path in (root/'fleet/owner-images').glob('*.json'):
            self.assertEqual(image.pin(json.loads(path.read_text()))['schema'],2)
