"""Verify owner-qualified OCI image archives before a byte-preserving test copy."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tarfile
import zipfile
from deployment import bundle as b

OWNERS = {
 'hypermesh-gateway': ('.github/workflows/package.yml','tested-runtime-image'),
 'hypermesh-plane': ('.github/workflows/core.yml','tested-core-runtime-image'),
}
SOURCE_REPOSITORIES = {
    'hypermesh-gateway': ('hyperme-sh/gateway', 1439103692),
    'hypermesh-plane': ('hyperme-sh/plane', 1439103613),
}
LIMIT=2*1024*1024*1024
INDEX='application/vnd.oci.image.index.v1+json'
CONFIG='application/vnd.oci.image.config.v1+json'


def _open_regular(path, flags):
    descriptor = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise ValueError('Owner image input must be a regular file')
    return descriptor


def _digest(stream):
    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    stream.seek(0)
    return 'sha256:' + digest


def sha(path):
    with open(path, 'rb', opener=_open_regular) as stream:
        return _digest(stream)


def pin(value):
    if value.get('schema') == 2:
        b.keys(value, ('schema','owner','source','source_revision','manifest_digest','config_digest','destination'), 'GHCR image pin')
        owner = value['owner']
        b.require(owner in OWNERS and value['destination'] == 'ghcr.io/hyperme-sh/spanopticon-'+owner, 'Unexpected image destination')
        package = 'core' if owner == 'hypermesh-plane' else 'runtime'
        b.require(value['source'] in (value['destination'], 'ghcr.io/hyperme-sh/'+owner+'/'+package), 'Unexpected GHCR source')
        b.require(b.matches(r'[0-9a-f]{40}',value['source_revision']), 'Invalid source revision')
        for key in ('manifest_digest','config_digest'):
            b.require(b.matches(b.DIGEST,value[key]), 'Invalid image digest')
        return value
    b.keys(value,('schema','owner','source_revision','run_id','artifact_id','artifact_digest','archive_digest',
                  'manifest_digest','config_digest','destination'),'owner image pin')
    owner=value['owner'];b.require(owner in OWNERS and type(value['schema']) is int and value['schema']==1,'Unsupported image owner')
    b.require(b.matches(r'[0-9a-f]{40}',value['source_revision']),'Invalid source revision')
    for key in ('run_id','artifact_id'):b.require(type(value[key]) is int and value[key]>0,'Invalid source artifact identity')
    for key in ('artifact_digest','archive_digest','manifest_digest','config_digest'):b.require(b.matches(b.DIGEST,value[key]),'Invalid digest')
    b.require(value['destination']=='ghcr.io/hyperme-sh/spanopticon-'+owner,'Unexpected image destination')
    return value


def provenance(value,run,artifact):
    value=pin(value);workflow,name=OWNERS[value['owner']]
    b.require(run.get('id')==value['run_id'] and run.get('head_sha')==value['source_revision']
              and run.get('head_branch')=='main' and run.get('event')=='push'
              and run.get('path')==workflow and run.get('status')=='completed' and run.get('conclusion')=='success',
              'Image source is not the pinned successful main qualification')
    repo, repo_id = SOURCE_REPOSITORIES[value['owner']]
    b.require(all(run.get(key, {}).get('full_name') == repo and run[key].get('id') == repo_id
                  for key in ('repository', 'head_repository')), 'Image source repository mismatch')
    linked=artifact.get('workflow_run',{})
    b.require(artifact.get('id')==value['artifact_id'] and artifact.get('name')==name and artifact.get('expired') is False
              and artifact.get('digest')==value['artifact_digest'] and linked.get('id')==value['run_id']
              and linked.get('head_sha')==value['source_revision'] and linked.get('head_branch')=='main'
              and linked.get('repository_id')==run['repository']['id']
              and linked.get('head_repository_id')==run['repository']['id'],'Artifact provenance mismatch')


def unpack(value, archive, output):
    value = pin(value)
    with open(archive, 'rb', opener=_open_regular) as source:
        b.require(_digest(source) == value['artifact_digest'], 'Owner artifact ZIP digest mismatch')
        with zipfile.ZipFile(source) as zipped:
            files = ('image.tar', 'image.sha256', 'image.ref')
            if 'runtime-inputs.json' in zipped.namelist():
                files += ('runtime-inputs.json',)
            b.require(sorted(zipped.namelist()) == sorted(files), 'Unexpected runtime artifact contents')
            for name in files:
                item = zipped.getinfo(name)
                limit = LIMIT if name == 'image.tar' else b.MAX_METADATA
                b.require(item.file_size <= limit, 'Artifact member too large')
                b.require(stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                          'Artifact member must be a regular file')
            checksum = zipped.read('image.sha256').decode().strip()
            b.require(checksum == value['archive_digest'].removeprefix('sha256:'),
                      'Owner checksum differs from pinned archive')

            output = Path(output)
            output.mkdir(mode=0o700)
            with zipped.open('image.tar') as member, (output / 'image.tar').open('x+b') as target:
                shutil.copyfileobj(member, target)
                target.seek(0)
                validated = _verify_archive(value, target)
            for name in files[1:]:
                with zipped.open(name) as member, (output / name).open('xb') as target:
                    shutil.copyfileobj(member, target)
    return validated


def verify(value, path):
    value = pin(value)
    with open(path, 'rb', opener=_open_regular) as stream:
        return _verify_archive(value, stream)


def _verify_archive(value, stream):
    b.require(os.fstat(stream.fileno()).st_size <= LIMIT
              and (value['schema'] == 2 or _digest(stream) == value['archive_digest']),
              'Image archive digest mismatch')
    verified={}
    runtime_configs=set()
    with tarfile.open(fileobj=stream,mode='r:') as archive:
        members={}
        for item in archive:
            b.require(len(members)<4096 and item.name not in members and
                      re.fullmatch(r'(?:index.json|manifest.json|repositories|oci-layout|blobs/?|blobs/sha256/?|blobs/sha256/[0-9a-f]{64})',item.name)
                      and (item.isfile() or item.isdir()),'Unsafe OCI archive member')
            members[item.name]=item
        def read(name,limit):
            member=members.get(name)
            b.require(member and member.isfile() and member.size<=limit,'Missing/oversized OCI metadata')
            with archive.extractfile(member) as stream:return stream.read(limit+1)
        def blob(descriptor,metadata=False):
            digest=descriptor.get('digest');size=descriptor.get('size')
            b.require(b.matches(b.DIGEST,digest) and type(size) is int and 0<size<=LIMIT,'Invalid OCI descriptor')
            name='blobs/sha256/'+digest.split(':')[1];member=members.get(name)
            b.require(member and member.isfile() and member.size==size,'Missing or mismatched image blob')
            if digest not in verified:
                with archive.extractfile(member) as stream:actual='sha256:'+hashlib.file_digest(stream,'sha256').hexdigest()
                b.require(actual==digest,'Image blob digest mismatch');verified[digest]=size
            return b.document(read(name,b.MAX_METADATA)) if metadata else None
        index=b.document(read('index.json',b.MAX_METADATA))
        b.require(index.get('schemaVersion')==2 and len(index.get('manifests',[]))==1,'Expected one OCI image root')
        root=index['manifests'][0];b.require(root['digest']==value['manifest_digest'],'Image root differs from pin')
        def visit(descriptor,depth=0):
            b.require(depth<8,'OCI graph depth exceeded')
            document=blob(descriptor,True)
            if descriptor.get('mediaType')==INDEX:
                b.require(0<len(document.get('manifests',[]))<=16,'Invalid image index')
                for child in document['manifests']:visit(child,depth+1)
            else:
                b.require(descriptor.get('mediaType')==b.OCI and document.get('schemaVersion')==2,'Unsupported image manifest')
                config=document['config'];data=blob(config,True)
                if config['digest']==value['config_digest']:
                    runtime_configs.add(config['digest'])
                    labels=data.get('config',{}).get('Labels',{})
                    b.require(config.get('mediaType')==CONFIG and data.get('os')=='linux' and data.get('architecture')=='amd64'
                              and labels.get('org.opencontainers.image.revision')==value['source_revision']
                              and labels.get('org.opencontainers.image.source')=='https://github.com/hyperme-sh/'+value['owner'],
                              'Image source labels/platform mismatch')
                b.require(len(document.get('layers',[]))<=128,'Too many image layers')
                for layer in document['layers']:blob(layer)
        visit(root)
        b.require(value['config_digest'] in runtime_configs,'Expected runtime config absent')
    return {'schema':1,'owner':value['owner'],'source_revision':value['source_revision'],
            'image':value['destination']+'@'+value['manifest_digest'],'blobs':verified,
            **{k:value[k] for k in ('archive_digest','run_id','artifact_id') if k in value}}
