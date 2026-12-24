"""One bounded QA training job from the project uploaded through the Files UI."""
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from r76.roundtrip import EXAMPLE, PROJECTS, RECEIPT, receipt, require, save, t, visit, web
from r68 import accept


def check_input(files, data):
    folder = PROJECTS + '/' + data['name']
    require(files.names(folder) == {'train.py', 'mtime.py'}, 'unexpected test project contents')
    files.confirm(folder + '/train.py', EXAMPLE.read_bytes())
    files.confirm(folder + '/mtime.py', EXAMPLE.read_bytes() + b'\n# updated in Cloud\n')


def allowance(session):
    g = t.g
    user = accept.identity(session)
    accept.released(session)
    require(not accept.workspace_pods(), 'CPU workspace present')
    accept.free_cards(session)
    if not g.state.get('request'):
        require(not any(row['state'] in ('ACTIVE', 'SCHEDULED') for row in user['grants']), 'QA in use')
        matches = t.api(session, t.P + '/requests?status=PENDING&limit=12')['items']
        if matches:
            require(len(matches) == 1 and matches[0]['reason'] == g.state['why'], 'other request')
            row = matches[0]
        else:
            row = g.post(session, t.P + '/requests', dict(
                pool='gpu-standard', gpu_tier='standard', gpu_scope='tier_extra',
                gpu_count=1, duration_seconds=3600, reason=g.state['why']))
        g.save(request=accept.own_request(session, row['id'])['id'])
    accept.approve(session)


def run(session, data):
    g = t.g
    project = 'projects/' + data['name']
    accept.identity(session)
    if not g.state.get('task'):
        require(not g.state.get('revoked'), 'trial closed')
        visit(lambda files: check_input(files, data))
        allowance(session)
        spec = dict(project=project, script='train.py', args=[], requirements=False, input='',
                    minutes=3, cpu=1, memory_gib=2)
        res = session.post(t.auth.base + t.jobs, json=spec, headers={'Idempotency-Key': data['run']},
                           timeout=20, allow_redirects=False)
        require(res.status_code in (200, 201), 'submission HTTP ' + str(res.status_code))
        g.save(task=str(uuid.UUID(res.json()['id'])))
    task = g.state['task']
    print('QA task', task)
    last = None
    deadline = time.monotonic() + 230
    while time.monotonic() < deadline:
        job = t.api(session, t.jobs + '/' + task)
        spec = job['spec']
        require(job['id'] == task and job['output'] == 'LabRuns/' + task and
                spec['project'] == project and not spec.get('project_source') and
                spec['script'] == 'train.py' and spec['minutes'] == 3 and spec['cpu'] == 1 and
                spec['memory_gib'] == 2 and not spec.get('args') and not spec.get('requirements'), 'job mismatch')
        if last != job['status']:
            last = job['status']
            print('QA status', last)
        if last in t.finished:
            break
        if last == 'running' and not g.state.get('card'):
            pods = g.get('pods', '-n', t.w.ns, '-l', 'app=lab-training')['items']
            if len(pods) == 1:
                pod, = pods
                require(pod['metadata']['name'].startswith('lab-train-' + task + '-') and
                        pod['spec']['containers'][0]['resources']['limits']['nvidia.com/gpu'] == '1',
                        'unexpected training pod')
                g.save(card=True)
                print('PASS one GPU on QA Job')
        time.sleep(1)
    require(last == 'succeeded', 'training did not succeed')
    log = job.get('log_tail', '')
    weight = re.findall(r'outputs/(linear-[-a-zA-Z0-9_]+\.pt)', log)
    require(len(weight) == 1 and 'T4' in log and '20/20' in log, 'training output')
    data.update(task=task, weight=weight[0])
    save(data)
    print('PASS GPU example completed 20 epochs and saved one weights file')


def main():
    require(t.g is accept.g and t.owner == web.QA == t.g.owner and
            web.svc.k('config', 'current-context') == web.CONTEXT, 'scope')
    data = receipt()
    require(data.get('uploaded') and not data.get('clean'), 'upload first')
    g = t.g
    suffix = '-retry' if 'cancelled' in data else ''
    g.file = RECEIPT.with_name(data['name'] + suffix + '-gpu.json')
    require(not g.file.is_symlink(), 'unexpected state')
    g.name = 'r76-' + data['name'][-12:] + suffix
    g.state = json.loads(g.file.read_text()) if g.file.exists() else dict(
        name=g.name, why='个人盘与网盘的单卡训练验收 ' + g.name)
    require(g.state['name'] == g.name, 'wrong receipt')
    g.save()
    with t.w.login(t.w.a) as s:
        s.headers['X-CSRF-Token'] = t.w.unquote(next(c.value for c in s.cookies if c.name == 'csrf_token'))
        if sys.argv[1:] == ['--retry-cancelled']:
            require(not suffix and g.state.get('revoked'), 'expected one already closed allowance')
            previous = t.api(s, t.jobs + '/' + str(uuid.UUID(g.state['task'])))
            require(previous['status'] == 'cancelled' and previous['spec']['project'] == 'projects/' + data['name']
                    and previous['id'] == g.state['task'], 'not a cancelled trial')
            accept.identity(s)
            accept.released(s)
            data.update(cancelled=previous['id'], run=str(uuid.uuid4()))
            save(data)
            print('PASS prior test cancelled and retired, ready for one new submission')
            return
        require(len(sys.argv) == 1, 'unexpected command')
        try:
            run(s, data)
        finally:
            if g.state.get('request') and accept.own_request(s, g.state['request'])['status'] == 'APPROVED':
                grant = accept.own_grant(s)
                g.save(grant=grant['id'])
                accept.retire(s)
            for _ in range(60):
                if all(j['status'] in t.finished for j in t.api(s, t.jobs)['items']) and t.ws.clean(s) and \
                        not g.get('pods', '-n', t.w.ns, '-l', 'app=lab-training')['items'] and \
                        not g.get('jobs', '-n', t.w.ns, '-l', 'app=lab-training')['items']:
                    break
                time.sleep(2)
            accept.released(s)
            accept.identity(s)


if __name__ == '__main__':
    os.umask(0o077)
    with RECEIPT.with_suffix('.lock').open('a') as guard, (t.folder / 'trial.lock').open('a') as trial:
        for handle in (guard, trial):
            fcntl.flock(handle, fcntl.LOCK_NB | fcntl.LOCK_EX)
        main()
