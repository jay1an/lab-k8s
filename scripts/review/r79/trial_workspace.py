"""Exercise inactive templates with the trial student's own signed-in Coder session."""

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import time
import urllib.parse
import uuid
import zlib

from trial_account import API, LAB, OPS, PRIVATE, ROOT, change, check, get, portal, private_file, row, uid
from trial_storage import project, train_code
from r71.versions import R73_TEMPLATES as PREVIOUS, R79_TEMPLATES as TARGET
from r71.template_bundle import CLI_DIGEST

BASE = '/api/v2/'
ENV = {'cpu': 'cpu-dev-diagnostics-r26', 'code': 'cpu-vscode-web-v4-145-2', 'gpu': 'gpu-t4-pytorch-r33'}


def post(student, path, body):
    page = student.get(portal.base + '/', timeout=25, allow_redirects=False)
    token = re.search(r'<meta[^>]+property="csrf-token"[^>]+content="([^"]+)"', page.text)
    check(page.status_code == 200 and token)
    result = student.post(
        portal.base + BASE + path,
        json=body,
        timeout=35,
        allow_redirects=False,
        headers={'X-CSRF-Token': token[1]},
    )
    print('Coder HTTP', result.status_code)
    check(result.status_code in (200, 201))
    return result.json()


class Workspace:
    def __init__(self, student, data, env, masked):
        self.student, self.data, self.env, self.masked = student, data, env, masked
        self.owner = uid(data['coder_user_id'])
        self.gpu = env == 'gpu'
        self.name = ('check-' if env == 'cpu' else env + '-') + data['proof'][:8]
        self.key = 'workspace' if env == 'cpu' else 'workspace_' + env
        self.slug = 'lab-gpu-t4' if self.gpu else 'lab-cpu-small'
        self.version = TARGET[self.slug]
        self.id = data.get(self.key)

    def validate(self, item, allow_previous=False):
        b = item['latest_build']
        versions = (self.version, PREVIOUS[self.slug]) if allow_previous else (self.version,)
        check(
            item['name'] == self.name
            and item['owner_id'] == self.owner
            and b['workspace_id'] == item['id']
            and b['template_version_id'] in versions
            and (not self.id or uid(item['id']) == uid(self.id))
        )
        return b

    def current(self):
        return self.validate(portal.api(self.student, BASE + 'workspaces/' + uid(self.id)))

    def setup(self):
        def params(version):
            raw = portal.api(self.student, BASE + 'templateversions/' + version + '/rich-parameters')
            keys = (
                'name',
                'type',
                'mutable',
                'required',
                'default_value',
                'validation_regex',
                'validation_min',
                'validation_max',
                'validation_monotonic',
                'ephemeral',
            )
            return [
                (tuple(r.get(k) for k in keys), [o['value'] for o in r.get('options') or []]) for r in raw
            ]

        check(params(self.version) == params(PREVIOUS[self.slug]))
        meta = portal.api(self.student, BASE + 'templateversions/' + self.version)
        template = portal.api(self.student, BASE + 'templates/' + uid(meta['template_id']))
        check(
            template['name'] == self.slug
            and meta['job']['status'] == 'succeeded'
            and template['active_version_id'] == PREVIOUS[self.slug]
        )
        menu = portal.api(self.student, BASE + 'workspaces?q=owner:me')
        check(menu['count'] == len(menu['workspaces']))
        target = []
        for item in menu['workspaces']:
            check(item['owner_id'] == self.owner)
            if item['name'] == self.name:
                target.append(item)
            else:
                check(
                    item['latest_build']['status'] == 'stopped'
                    and item['id']
                    in [self.data.get(key) for key in ('workspace', 'workspace_code', 'workspace_gpu')]
                )
        if target:
            (item,) = target
        else:
            check(self.id is None and not self.masked)
            values = dict(
                cpu='1', memory='2', gpu_count=str(int(self.gpu)), host='auto', environment=ENV[self.env]
            )
            if self.gpu:
                values.update(gpu_type_id='tesla-t4-16gb')
            payload = dict(
                name=self.name,
                template_version_id=self.version,
                rich_parameter_values=[dict(name=k, value=v) for k, v in values.items()],
            )
            item = post(self.student, 'users/' + self.owner + '/workspaces', payload)
        b = self.validate(item, allow_previous=True)
        self.id = self.data[self.key] = uid(item['id'])
        private_file(PRIVATE, self.data)
        if b['status'] == 'stopped':
            b = post(
                self.student,
                'workspaces/' + self.id + '/builds',
                dict(transition='start', template_version_id=self.version),
            )
        check(b['transition'] == 'start' and b['template_version_id'] == self.version)

    def wait(self, action):
        start = time.monotonic()
        while time.monotonic() - start < 260:
            build = self.current()
            check(build['transition'] == action)
            if build['job']['status'] in ('failed', 'canceled'):
                print('Coder', action, build['status'], build['job']['status'])
                raise RuntimeError('workspace build did not complete')
            if build['job']['status'] == 'succeeded':
                if action == 'stop' and build['status'] == 'stopped':
                    return
                ready = [
                    a
                    for resource in build['resources']
                    for a in resource.get('agents') or []
                    if a['status'] == 'connected' and a.get('lifecycle_state') == 'ready'
                ]
                if len(ready) == 1 and build['status'] == 'running':
                    print('PASS agent ready', self.env, round(time.monotonic() - start, 1), 's')
                    return uid(ready[0]['id'])
            time.sleep(2)
        raise RuntimeError('timeout')

    def release(self):
        b = self.current()
        if b['status'] in ('running', 'failed') and b['transition'] == 'start':
            stopped = post(self.student, 'workspaces/' + self.id + '/builds', dict(transition='stop'))
            check(stopped['workspace_id'] == self.id)
            self.wait('stop')
        check(self.current()['status'] == 'stopped')

    def assert_pod(self):
        (pod,) = get('pods', ns='coder-u-' + self.owner, selector=LAB + 'workspace-id=' + self.id)['items']
        gpu = sum(int(c['resources']['limits'].get('nvidia.com/gpu', 0)) for c in pod['spec']['containers'])
        check(pod['status']['phase'] == 'Running' and gpu == int(self.gpu))
        claims = {
            v['persistentVolumeClaim']['claimName']
            for v in pod['spec']['volumes']
            if 'persistentVolumeClaim' in v
        }
        check('home-' + self.owner.replace('-', '') in claims)
        external = {v for v in claims if v.startswith('exchange-')}
        check(external == (set() if self.masked else {'exchange-' + self.data['storage_id']}))
        print('PASS GPU count', gpu, 'and exchange mount', not self.masked)

    def terminal(self, agent):
        marker = 'R79_WS_' + secrets.token_hex(8)
        folder = project(self.data)
        check(re.fullmatch(r'r79-[0-9a-f]{24}', folder))
        proof = hashlib.sha256(self.data['proof'].encode()).hexdigest()
        script = hashlib.sha256(train_code(self.data)).hexdigest()
        runs = uid(self.data['task'])
        program = f"""
import base64,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
os.chdir(Path.home())
def digest(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()
try:
    assert digest('projects/{folder}/train.py')=='{script}'
    assert digest('LabRuns/{runs}/project/proof.txt')=='{proof}'
    if {self.masked}:
        assert not Path('/exchange/{folder}.txt').exists() and not os.path.ismount('/exchange')
    else:
        assert digest('/exchange/{folder}.txt')=='{proof}'
    assert shutil.which('lab')=='/tmp/lab-student-env/bin/lab'
    assert digest('/tmp/lab-student-env/lab_train.py')=='{CLI_DIGEST}'
    assert os.environ['VIRTUAL_ENV'] in sys.executable
    assert '/simple/' in os.environ['PIP_INDEX_URL']
    link=subprocess.check_output(['lab','train','train.py'],cwd='projects/{folder}',text=True)
    assert link.startswith('https://coder.lab.apple1ab.site/lab/training/new#train=')
    raw=json.loads(base64.urlsafe_b64decode(link.strip().split('#train=')[1]+'==='))
    assert raw['project']=='projects/{folder}' and raw['script']=='train.py'
    if {self.gpu}:
        import torch
        assert torch.cuda.is_available() and torch.cuda.device_count()==1
        assert torch.arange(8,device='cuda').sum().item()==28
except Exception as error:
    print('R53_ERROR_check_'+type(error).__name__,flush=True)
    raise
print('{marker}',flush=True)
"""
        code = base64.b64encode(zlib.compress(program.encode())).decode()
        # Give Coder's streaming PTY time to drain a short-lived command before it exits.
        command = f"""python -uB -c "import base64,zlib;exec(zlib.decompress(base64.b64decode('{code}')))"; sleep 0.5"""
        cookie = '; '.join(
            c.name + '=' + c.value
            for c in self.student.cookies
            if c.domain.lstrip('.') in ('coder.lab.apple1ab.site', 'lab.apple1ab.site')
        )
        check('coder_session_token=' in cookie)
        for attempt in range(3):
            query = urllib.parse.urlencode(
                dict(height=24, width=120, reconnect=str(uuid.uuid4()), command=command)
            )
            req = dict(
                timeout=70,
                cookie=cookie,
                marker=marker,
                url='wss://coder.lab.apple1ab.site/api/v2/workspaceagents/' + agent + '/pty?' + query,
            )
            result = subprocess.run(
                ['node', OPS / 'r52/terminal.cjs'],
                input=json.dumps(req),
                text=True,
                timeout=90,
                capture_output=True,
                env=dict(os.environ, R42_WS_MODULE=str(ROOT / 'web/lab-portal/node_modules/ws')),
            )
            if not result.returncode:
                break
            # A newly connected agent can precede its terminal relay. Never
            # repeat an assertion, failed login or a command with side effects.
            if 'received: false' not in result.stderr or attempt == 2:
                print(
                    result.stderr[:310]
                    if result.stderr.startswith(('PTY ', 'R53_ERROR_check_'))
                    else 'PTY failed'
                )
                raise RuntimeError('terminal check failed')
            print('PTY relay not ready yet, rechecking the read-only probe')
            time.sleep(2)
        print('PASS terminal, environment, lab command, project and output bytes', self.env)


def exercise(session, data, action):
    masked = action == 'revoked'
    env = 'cpu' if action in ('workspace', 'revoked') else action
    check(data.get('reopened') and not data.get('graduated') and env in ENV)
    plan = row(session, data)
    check(plan['stage'] == 'ready' and plan['observed']['exchange'] != masked)
    with portal.login(data) as student:
        ws = Workspace(student, data, env, masked)
        ws.setup()
        try:
            agent = ws.wait('start')
            check(row(session, data)['busy'])
            change(session, data, 'graduate', busy=True)
            print('PASS active workspace prevented graduation')
            ws.assert_pod()
            ws.terminal(agent)
        finally:
            ws.release()
        for _ in range(30):
            if not row(session, data)['busy']:
                break
            time.sleep(2)
        check(not row(session, data)['busy'])
        usage = portal.api(student, API + '/me')['usage']
        check(
            all(
                usage[part]['workspaces'] == usage[part]['gpu_standard'] == 0
                for part in ('usage', 'reserved')
            )
        )
        if not masked:
            data['workspace_busy'] = True
        data.setdefault('templates', {})['revoked' if masked else env] = ws.version
        private_file(PRIVATE, data)
        print('PASS student stop and no remaining reservation', env)
