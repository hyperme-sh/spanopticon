"""Verify optional fleet assets through both deployment consumers."""
import json
from html.parser import HTMLParser
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid
from deployment import bundle as b
from deployment.artifact_files import open_directory, open_regular, write_new
from deployment.publish import REPOSITORY, QUALIFIER, admitted
from deployment.runtime import deploy, selection, assets, compose_check, helm_check, command
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from assemble_test_bundle import assemble
from assurance import settings

INDEPENDENT_IMAGES = frozenset({
    'ghcr.io/hyperme-sh/plane/runtime',
    'ghcr.io/hyperme-sh/plane/core',
    'ghcr.io/hyperme-sh/hypermesh-plane/runtime',
    'ghcr.io/hyperme-sh/hypermesh-plane/core',
    'ghcr.io/hyperme-sh/gateway/runtime',
    'ghcr.io/hyperme-sh/hypermesh-gateway/runtime',
})

PORTAL_IMAGE = 'ghcr.io/hyperme-sh/controlplane-portal/runtime'
PORTAL_FOOTER = (
    'fetch("http://127.0.0.1:8080/signed-out",'
    '{redirect:"error",signal:AbortSignal.timeout(8000)})'
    '.then(response=>{if(!response.ok)throw Error("Portal did not serve signed-out HTML");'
    'return response.text()}).then(html=>process.stdout.write(html))'
    '.catch(()=>{process.exitCode=1})'
)


class FooterParagraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.footers = []
        self.footer = None
        self.paragraph = None

    def handle_starttag(self, tag, attrs):
        if tag == 'footer':
            self.footer = []
        elif tag == 'p' and self.footer is not None:
            self.paragraph = []

    def handle_data(self, data):
        if self.paragraph is not None:
            self.paragraph.append(data)

    def handle_endtag(self, tag):
        if tag == 'p' and self.paragraph is not None:
            self.footer.append(' '.join(''.join(self.paragraph).split()))
            self.paragraph = None
        elif tag == 'footer' and self.footer is not None:
            self.footers.append(self.footer)
            self.footer = self.paragraph = None


def check_portal_footer(html, candidate, component):
    parser = FooterParagraphs()
    parser.feed(html.decode('utf-8'))
    parser.close()
    release = f"Version {component['version']} · Build {component['source_revision'][:12]}"
    bundle = f'Spanopticon bundle {candidate}'
    b.require(any(release in footer
                  and [label for label in footer if label.startswith('Spanopticon bundle ')] == [bundle]
                  for footer in parser.footers),
              'Portal did not render its qualified release and exact bundle tag in the same footer')


def probe_portal(execute, command_prefix, candidate, component):
    if component is not None:
        check_portal_footer(execute([*command_prefix, 'node', '-e', PORTAL_FOOTER]), candidate, component)


def qualification_image_digests(components):
    b.require(isinstance(components, dict) and components, 'Expected a fleet component inventory')
    images = {}
    for name, component in components.items():
        b.validate_component(component)
        image = component['image']
        expected = component.get('image_digest')
        repository, _, tag = image.rpartition(':')
        if repository in INDEPENDENT_IMAGES:
            b.require(b.matches('v' + b.VERSION, tag), 'Plane and Gateway require an explicit semver tag')
            b.require('image_digest' not in component, 'Plane and Gateway resolve image digests at pull time')
        else:
            b.require(b.matches(b.DIGEST, expected), f'{name}: reviewed qualification image digest required')
        b.require(images.setdefault(image, expected) == expected, f'{image}: conflicting image digests')
    return images


def inputs(root):
    root = Path(root).absolute()
    b.require(root.resolve(strict=True) == root, 'Symlinked fleet inputs are unsupported')
    with open_directory(root) as directory, open_regular('test.json', dir_fd=directory) as stream:
        raw = stream.read(b.MAX_METADATA + 1)
    b.require(len(raw) <= b.MAX_METADATA, 'Fleet metadata exceeds size limit')
    declaration = b.document(raw)
    b.keys(declaration,('schema','components','assurance'),'fleet inputs')
    b.require(type(declaration['schema']) is int and declaration['schema']==1,'Unsupported fleet schema')
    settings(declaration['assurance'])
    qualification_image_digests(declaration['components'])
    for name in ('compose.json','chart.tgz'):
        path=root/name
        b.require(path.is_file() and not path.is_symlink(),'Missing regular fleet deployment asset')
    return declaration


def assemble_input(root,output,env):
    declaration=inputs(root)
    revision,run=env.get('GITHUB_SHA'),env.get('GITHUB_RUN_ID')
    b.require(b.matches(r'[0-9a-f]{40}',revision) and b.matches(r'[1-9][0-9]*',run),'Expected source/run identity')
    metadata={'schema':1,'candidate':'0.24.0-test.'+run,'source_revision':revision,'components':declaration['components']}
    reference=assemble(metadata,Path(root)/'compose.json',Path(root)/'chart.tgz',REPOSITORY,output)
    receipt={'schema':1,'channel':'latest','selector':metadata['candidate'],'next':'0.24.0',
             'bundle_reference':reference,'candidate':metadata['candidate']}
    with open_directory(output) as directory:
        write_new(directory, 'selection.json', (json.dumps(receipt) + '\n').encode())
    layout,_,lock=selection(output)
    portal=lock['components'].get('portal')
    if portal is not None:
        b.require(portal['image'].rpartition(':')[0] == PORTAL_IMAGE, 'Unexpected Portal owner image repository')
    payload=assets(layout,lock)
    compose_check(b.document(payload['compose']),lock,declaration['assurance'])
    # Rendering is validated without applying or creating credentials in PR runs.
    rendered=command(['helm','template','fleet-validation',str(Path(root).resolve()/'chart.tgz'),
                      '--namespace','fleet-validation'])
    helm_check(rendered,lock,declaration['assurance'],'fleet-validation')
    return declaration,reference


def native(args):
    return command(args,timeout=240)


def preload_fleet_images(components, docker_context, kube_context, execute):
    images = qualification_image_digests(components)
    for image, expected in images.items():
        pulled = execute(['docker', '--context', docker_context, 'pull', image])
        digests = [line for line in pulled.splitlines() if line.startswith(b'Digest: ')]
        if expected is None:
            b.require(len(digests) == 1 and b.matches(b.DIGEST, digests[0].decode().removeprefix('Digest: ')),
                      f'{image}: missing pulled manifest digest')
        else:
            b.require(digests == [f'Digest: {expected}'.encode()], f'{image}: pulled manifest digest differs')
    execute(['kind', 'load', 'docker-image', *images, '--name', kube_context.removeprefix('kind-')])


def qualify(root,output,env=None,*,docker_context='default',kube_context=None,apply=deploy,execute=native):
    env=dict(os.environ) if env is None else env
    b.require(env.get('GITHUB_REPOSITORY')=='hyperme-sh/spanopticon'
              and env.get('GITHUB_EVENT_NAME')=='push' and env.get('GITHUB_REF')=='refs/heads/main'
              and env.get('GITHUB_WORKFLOW_REF')==QUALIFIER
              and b.matches(r'[1-9][0-9]*',env.get('GITHUB_RUN_ATTEMPT')),
              'Only the main fleet qualification workflow may apply')
    b.require(kube_context and kube_context.startswith('kind-spanopticon-fleet-'),
              'Qualification requires a disposable kind-spanopticon-fleet-* context')
    b.require(docker_context=='default','Qualification uses the disposable job Docker daemon')
    output=Path(output);output.mkdir(mode=0o700)
    declaration,reference=assemble_input(root,output/'oci',env)
    portal=declaration['components'].get('portal')
    assurance=declaration['assurance'];_,secret_names=settings(assurance)
    try:credentials=b.document(env.get('FLEET_TEST_CREDENTIALS','{}'))
    except (ValueError,TypeError):raise ValueError('Invalid fleet qualification credentials') from None
    b.require(set(credentials)==set(secret_names) and all(isinstance(v,str) and 0<len(v)<=65536 for v in credentials.values()),
              'Supply exactly the selected assurance credentials')
    preload_fleet_images(declaration['components'], docker_context, kube_context, execute)
    name='sp-fleet-'+uuid.uuid4().hex[:12]
    receipts={};created=False;compose_attempted=False;saved={}
    with tempfile.TemporaryDirectory(prefix='fleet-qualification-') as directory:
        scratch=Path(directory)
        compose_command=['docker','--context',docker_context,'compose','--env-file',os.devnull,'-p',name,
                         '-f',str(scratch/'compose/compose.resolved.json')]
        helm_portal=['kubectl','--context',kube_context,'-n',name,'exec','deployment/portal','--']
        try:
            execute(['kubectl','--context',kube_context,'create','namespace',name]);created=True
            for secret,value in credentials.items():
                path=scratch/secret;path.write_text(value);path.chmod(0o444)
                variable='SPANOPTICON_SECRET_'+secret.upper().replace('-','_')+'_FILE'
                saved[variable]=os.environ.get(variable);os.environ[variable]=str(path)
                execute(['kubectl','--context',kube_context,'-n',name,'create','secret','generic',secret,'--from-file=token='+str(path)])
            compose_attempted=True
            receipts['compose']=apply(output/'oci','compose',name,assurance,scratch/'compose',
                                      apply=True,context=docker_context,preloaded_images=True)
            candidate=receipts['compose']['candidate']
            probe_portal(execute,[*compose_command,'exec','-T','portal'],candidate,portal)
            receipts['helm']=apply(output/'oci','helm',name,assurance,scratch/'helm',
                                   apply=True,context=kube_context,preloaded_images=True)
            # Exercise an upgrade with the same immutable assets as well as first install.
            probe_portal(execute,helm_portal,candidate,portal)
            apply(output/'oci','helm',name,assurance,scratch/'upgrade',
                  apply=True,context=kube_context,preloaded_images=True)
            probe_portal(execute,helm_portal,candidate,portal)
        finally:
            try:
                if compose_attempted and (scratch/'compose/compose.resolved.json').exists():
                    execute([*compose_command,'down'])
            finally:
                try:
                    if created:execute(['kubectl','--context',kube_context,'delete','namespace',name,'--wait=true','--timeout=90s'])
                finally:
                    for variable,old in saved.items():
                        if old is None:os.environ.pop(variable,None)
                        else:os.environ[variable]=old
    record={'schema':'spanopticon-fleet-qualification/v1','source_revision':env['GITHUB_SHA'],
            'run_id':env['GITHUB_RUN_ID'],'run_attempt':env['GITHUB_RUN_ATTEMPT'],
            'bundle_reference':reference,'receipts':receipts}
    # Reserve no success record until both engines, upgrade and cleanup succeed.
    path=output/'qualification.json';path.write_text(json.dumps(record,sort_keys=True,indent=2)+'\n')
    try:admitted(output,env)
    except Exception:
        path.unlink();raise
    return record
