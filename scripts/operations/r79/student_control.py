"""Private R79 protocol. The portal and worker never exchange login credentials."""

import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import uuid

import requests

from student_access import SECRET as SYNC_SECRET, validate as check_secret

HERE = Path(__file__).resolve().parent
OPS = HERE.parent
ROOT = OPS.parents[1]
sys.path.insert(0, str(OPS))
import operator_site
from operator_site import CONTEXT
from member_contract import ISSUER as ISSUER

CONTROL = operator_site.control_root(ROOT)
STATE = CONTROL / operator_site.QUEUE
KUBE = ['/usr/bin/kubectl', '--context', CONTEXT]
LAB = 'lab.example/'
USER = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}')
STORAGE = re.compile(r'[0-9a-f]{32}')


class Guard(Exception):
    """Only these codes may be reported. Never include an HTTP body or command line."""

    def __init__(self, issue='verification', *, retry=False):
        self.issue, self.retry = issue, retry
        super().__init__(issue)


def check(ok, issue='verification', *, retry=False):
    if not ok:
        raise Guard(issue, retry=retry)


def private(path, directory=False):
    info = path.lstat()
    check(
        not path.is_symlink()
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077
        and (path.is_dir() if directory else path.is_file() and info.st_nlink == 1),
        'credentials',
    )


def pin(file, data):
    file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    check(
        not file.parent.is_symlink()
        and file.parent.stat().st_uid == os.getuid()
        and not file.parent.stat().st_mode & 0o077,
        'storage',
    )
    if not file.exists() and not file.is_symlink():
        with tempfile.TemporaryDirectory(dir=file.parent) as directory:
            temporary = Path(directory) / 'receipt'
            with temporary.open('x') as out:
                os.fchmod(out.fileno(), 0o600)
                json.dump(data, out)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, file)
    private(file)
    check(json.loads(file.read_bytes()) == data, 'storage')


def uid(value):
    check(isinstance(value, str) and len(value) == 36, 'identity')
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        raise Guard('identity') from None
    check(parsed.int and value == str(parsed), 'identity')
    return value


def kube(*args, data=None, timeout=55):
    result = subprocess.run([*KUBE, *args], input=data, capture_output=True, timeout=timeout)
    check(result.returncode == 0, 'unavailable', retry=True)
    return result.stdout


def get(kind, name=None, ns=None, *, optional=False, selector=None):
    args = ['get', kind]
    if name:
        args.append(name)
    if ns:
        args.extend(['-n', ns])
    if optional:
        args.append('--ignore-not-found')
    if selector:
        args.extend(['-l', selector])
    raw = kube(*args, '-o', 'json')
    return json.loads(raw) if raw else None


def secret(name, ns='lab-policy'):
    return {
        key: base64.b64decode(value, validate=True).decode()
        for key, value in get('secret', name, ns)['data'].items()
    }


def service_ip(name, ns):
    address = get('service', name, ns)['spec']['clusterIP']
    check(re.fullmatch(r'172\.21\.\d+\.\d+', address), 'unavailable')
    return address


def context():
    os.umask(0o077)
    operator_site.load(ROOT)
    for path in (STATE, STATE / 'private', STATE / 'evidence'):
        path.mkdir(mode=0o700, exist_ok=True)
        check(
            path.is_dir()
            and not path.is_symlink()
            and path.stat().st_uid == os.getuid()
            and path.stat().st_mode & 0o077 == 0
        )


@contextmanager
def policy():
    """Use the authenticated local Kubernetes connection, never the public route."""
    item = get('secret', SYNC_SECRET, 'lab-policy')
    check_secret(item)
    token = base64.b64decode(item['data']['token'], validate=True).decode()
    cmd = [
        *KUBE,
        '-n',
        'lab-policy',
        'port-forward',
        '--address=127.0.0.1',
        'service/lab-policy-internal',
        ':8100',
    ]
    with (
        subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as proc,
        requests.Session() as session,
    ):
        try:
            check(select.select([proc.stdout], [], [], 15)[0], 'unavailable', retry=True)
            origin = re.match(r'Forwarding from 127\.0\.0\.1:(\d+) -> ', proc.stdout.readline())
            check(origin, 'unavailable', retry=True)
            session.trust_env = False
            session.headers['Authorization'] = 'Bearer ' + token
            url = 'http://127.0.0.1:' + origin[1] + '/internal/v1/student-services/'

            def post(endpoint, **fields):
                check(proc.poll() is None, 'unavailable', retry=True)
                check(endpoint in ('claim', 'report', 'exchange', 'projects'))
                response = session.post(url + endpoint, json=fields, timeout=25, allow_redirects=False)
                check(
                    response.status_code == 200,
                    'changed' if response.status_code == 409 else 'unavailable',
                    retry=response.status_code >= 500,
                )
                return response.json()

            yield post
        finally:
            proc.terminate()


ACCESS = json.loads((ROOT / 'services/lab-policy/internal/model/student_access.json').read_bytes())
GPU_CHOICES = frozenset((choice['gpus'], choice.get('training', '')) for choice in ACCESS['gpu_choices'])


def training_permission(settings):
    """Accept only combinations present in this consumer's reviewed catalog."""
    cards, mode = settings.get('gpus'), settings.get('training', '')
    check(type(cards) is int and isinstance(mode, str) and (cards, mode) in GPU_CHOICES)
    check(type(settings.get('projects')) is bool and type(settings.get('exchange')) is bool)
    teachers = settings.get('advisors', [])
    check(
        isinstance(teachers, list)
        and len(teachers) <= ACCESS['max_advisors']
        and all(isinstance(k, str) and re.fullmatch('[0-9a-f]{64}', k) for k in teachers)
        and len(set(teachers)) == len(teachers),
        'advisor',
    )
    return bool(cards or mode)


class Job:
    def __init__(self, post, task):
        self.post, self.task = post, task
        self.key = dict(id=uid(task['id']), lease=uid(task['lease']), revision=task['revision'])
        self.user = task['username']
        self.sub = uid(task['idp_id'])
        self.owner = uid(task['coder_user_id']) if task.get('coder_user_id') else None
        self.actor = uid(task['actor'])
        self.settings, self.observed = task['settings'], task['observed'].copy()
        check(
            self.owner != self.actor and USER.fullmatch(self.user) and self.key['revision'] > 0, 'identity'
        )
        check(task.get('retirement', '') in ('', 'checking', 'retiring'))
        self.training = training_permission(self.settings)
        self.ns = 'coder-u-' + self.owner if self.owner else None
        self.finished = False
        self.stage = task['stage']

    def report(self, stage, **fields):
        check(not self.finished)
        check(self.post('report', **self.key, stage=stage, **fields)['ok'])
        if stage != 'renew':
            self.stage = stage
            self.finished = True

    def wait(self, stage):
        self.report(stage, observed=self.observed)

    def projects(self, action, **fields):
        check(not self.finished and self.owner and action in ('open', 'close'))
        return self.post('projects', **self.key, action=action, **fields)['view']

    def exchange(self, action='read', *, generation=0, pvc_uid=''):
        check(not self.finished and self.owner)
        return self.post('exchange', **self.key, action=action, generation=generation, pvc_uid=pvc_uid)[
            'binding'
        ]
