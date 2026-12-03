"""Ordered owner reconciliation with private atomic per-step checkpoints."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

STEPS=('user','auth','acl','keycloak')


def require_private_file(descriptor):
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError('Private startup file required')


def read_private_descriptor(fd):
    try:
        require_private_file(fd)
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError('Startup file exceeds limit')
        return raw
    finally:
        os.close(fd)


def private_file(path):
    path=Path(path)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    return read_private_descriptor(fd)


@contextmanager
def private_directory(path):
    selected = Path(path).absolute()
    expected = selected.lstat()
    if not stat.S_ISDIR(expected.st_mode) or selected.resolve(strict=True) != selected:
        raise ValueError('Startup state must use a real directory path')
    directory = os.open(selected, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if not os.path.samestat(expected, info) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError('Private startup state directory required')
        yield directory
    finally:
        os.close(directory)


@contextmanager
def state_directory(path):
    selected = Path(path).absolute()
    if selected.parent.resolve() != selected.parent:
        raise ValueError('Startup state must use a real directory path')
    selected.mkdir(mode=0o700, parents=True, exist_ok=True)
    with private_directory(selected) as descriptor:
        yield descriptor


@contextmanager
def state_lock(directory):
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = os.open('lock', flags, 0o600, dir_fd=directory)
    try:
        require_private_file(descriptor)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def atomic_at(directory, name, value):
    staged = '.startup-' + uuid4().hex
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staged, name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(staged, dir_fd=directory)
        except FileNotFoundError:
            pass


def atomic(path, value):
    path = Path(path)
    with private_directory(path.parent) as directory:
        atomic_at(directory, path.name, value)


def result(step,value,stamp,person_id):
    if not isinstance(value,dict) or value.get('mapping_sha256')!=stamp:
        raise ValueError('Owner startup mapping differs: '+step)
    selected=value.get('person_id')
    if not isinstance(selected,str) or not selected or (person_id is not None and selected!=person_id):
        raise ValueError('Owner startup person differs: '+step)
    expected='bound' if step=='auth' else 'reconciled'
    if value.get('status')!=expected:raise ValueError('Owner startup step incomplete: '+step)
    # Store only the response contract, never a peer's arbitrary fields/secrets.
    allowed={'schema_version','mapping_sha256','person_id','tenant_id','network_id','organizations',
             'broker_subject','status','permissions','grant_count','keycloak_admin','application_permissions'}
    if set(value)-allowed:raise ValueError('Unexpected owner response fields: '+step)
    return value


def run(config, state_dir, call, *, validate, fingerprint):
    # Validate every binding before opening the state directory or calling peers.
    config=validate(config);stamp=fingerprint(config)
    with state_directory(state_dir) as state_fd, state_lock(state_fd):
        try:
            descriptor = os.open('state.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=state_fd)
            state = json.loads(read_private_descriptor(descriptor))
        except FileNotFoundError:
            state = {'mapping_sha256': stamp, 'steps': {}}
        if (not isinstance(state, dict) or set(state) != {'mapping_sha256', 'steps'}
                or state['mapping_sha256'] != stamp or not isinstance(state['steps'], dict)):
            raise ValueError('Stored startup mapping differs')
        if set(state['steps'])-set(STEPS):raise ValueError('Unknown stored startup step')
        person_id=None;current={}
        for step in STEPS:
            # Reconcile is idempotent at each owner. Rechecking every earlier
            # result prevents a saved checkpoint from authorizing stale grants.
            value=result(step,call(step,config,dict(current)),stamp,person_id)
            previous=state['steps'].get(step)
            if previous:
                # User's subject may become bound in Auth's following step.
                before={k:v for k,v in previous.items() if k!='broker_subject'}
                after={k:v for k,v in value.items() if k!='broker_subject'}
                if before!=after:raise ValueError('Previously reconciled startup step changed: '+step)
                old_subject=previous.get('broker_subject')
                if old_subject is not None and value.get('broker_subject')!=old_subject:
                    raise ValueError('Stored broker subject changed: '+step)
            person_id=value['person_id'];current[step]=value
            state['steps'][step]=value;atomic_at(state_fd,'state.json',state)
        return {'status':'reconciled','mapping_sha256':stamp,'person_id':person_id,'steps':list(STEPS)}
