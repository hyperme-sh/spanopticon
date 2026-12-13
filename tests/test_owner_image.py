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
