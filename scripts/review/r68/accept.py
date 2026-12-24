"""End-to-end R44-only approval and training. Never adjust account limits or start an existing workspace."""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess as sp
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[3]
DDP = sys.argv[1:2] == ['--ddp']
CARDS = 2 if DDP else 1
EXCHANGE = DDP or sys.argv[1:2] == ['--exchange']
if DDP:
    sys.path.insert(0, str(ROOT / 'scripts/review/r72'))
    import ddp_trial
CAPACITY = EXCHANGE or sys.argv[1:2] == ['--capacity']
NESTED = CAPACITY or sys.argv[1:2] == ['--project-input']
OUT = ROOT / ('target/r72' if DDP else 'target/r71' if EXCHANGE else 'target/r70' if CAPACITY else 'target/r69' if NESTED else 'target/r68')
if EXCHANGE:
    sys.path.insert(0, str(ROOT / 'scripts/operations/r71'))
    from versions import TEMPLATES
    sys.path.insert(0, str(ROOT / 'scripts/review/r71'))
    import cloud_sample
sys.path.insert(0, str(ROOT / 'scripts/operations/r58'))
import trial as t

check, g, api, P = t.require, t.g, t.api, t.P
QA = '5453e237-fd55-41db-9610-4eb255ae3283'


def identity(s):
    check(t.owner == QA and t.w.a['username'] == 'r44qaabf396' and t.w.read(s)['status'] == 'stopped', 'wrong QA or original workspace')
    me = api(s, P + '/me')
    check(me['subject']['coder_user_id'] == QA and not me['subject']['is_admin'] and me['usage']['limits'] == t.baseline,
          'account limits changed')
    return me


def workspace_pods():
    # A Cloud-originated job does not require a Coder workspace at all.
    return g.get('pods', '-n', t.w.ns, '-l', 'lab.example/workspace-id')['items']


def released(s):
    check(t.ws.clean(s) and all(j['status'] in t.finished for j in api(s, t.jobs)['items']),
          'live QA reservation or Job')
    for resource in ('jobs', 'pods'):
        check(not g.get(resource, '-n', t.w.ns, '-l', 'app=lab-training')['items'], 'remaining task resources')
    print('PASS no training or workspace usage, no training Jobs or Pods')


def free_cards(s):
    tier = api(s, P + '/gpu-types')['tiers']['standard']
    check(tier['capacity_known'] and tier['total'] == 4 and tier['available'] >= 2, 'T4 busy')
    return tier['available']


def trial_project():
    return ddp_trial.project(t.relative_sample) if DDP else None


def prepare(s):
    state = g.state
    user = identity(s)
    check(not state.get('installed') and not state.get('deleted') and not state['tasks'], 'already installed')
    if not state.get('wid'):
        released(s)
        check(not any(row['state'] in ('ACTIVE', 'SCHEDULED') for row in user['grants']), 'QA grant in use')
        check(not api(s, P + '/requests?status=PENDING&limit=12')['items'], 'pending request')
        check(not os.path.lexists(OUT / 'done'), 'already closed')
        if DDP:
            profile, = api(s, P + '/training/capabilities')['profiles']
            check(profile['available'] == 4 and profile['max_free_on_node'] == 2, 'wait for idle T4 pair')
        g.save(available=free_cards(s), why=('双卡分布式训练验收 ' if DDP else '单卡图像模型训练验收 ') + g.name)
    if EXCHANGE:
        check(api(s, P + '/training/capabilities')['exchange'], 'exchange admission closed')
        cloud_sample.sample(t, script=trial_project())
        return
    t.setup_cpu(s)
    t.install(s, nested=NESTED)
    t.ws.transition(s, state, 'stop')
    t.ws.released(s, state)
    identity(s)
    print('PASS CPU stopped, project persisted, base limits 1 CPU, 2 GiB, zero GPUs')


def own_request(s, key):
    row = api(s, P + '/requests/' + str(uuid.UUID(key)))
    check(row['subject_id'] == QA and row['id'] == key and row['reason'] == g.state['why'] and
          row['pool'] == 'gpu-standard' and row['gpu_scope'] == 'tier_extra' and
          row['spec']['gpu_standard'] == CARDS and not row['spec']['gpu_premium'] and
          row['duration_seconds'] == 3600 and not row.get('workspace_id'), 'unexpected request')
    return row


def own_grant(s):
    request = own_request(s, g.state['request'])
    check(request['status'] == 'APPROVED' and request.get('grant_id'), 'not approved')
    user = identity(s)
    grant, = [r for r in user['grants'] if r['id'] == request['grant_id'] and r['request_id'] == request['id']]
    check(grant['subject_id'] == QA and not grant.get('workspace_id') and grant['spec']['gpu_scope'] == 'tier_extra' and
          grant['spec']['max_spec']['gpu_standard'] == CARDS and grant['id'] == g.state.get('grant', grant['id']),
          'grant ownership')
    return grant


def approve(s):
    key = g.state['request']
    row = own_request(s, key)
    if row['status'] == 'PENDING':
        check(not g.state.get('grant'), 'grant changed')
        identity(s)
        released(s)
        with t.operator() as admin:
            now = datetime.now(timezone.utc).replace(microsecond=0)
            res = g.post(admin, P + '/admin/requests/' + key + '/approve', dict(
                valid_from=now.isoformat(), valid_until=(now + timedelta(hours=1)).isoformat(),
                reason=g.state['why'], gpu_count=CARDS))
            grant = res['grant']
            check(grant['subject_id'] == QA and grant['request_id'] == key, 'returned a different grant')
            g.save(grant=grant['id'])
    grant = own_grant(s)
    check(grant['state'] == 'ACTIVE', 'grant inactive')
    g.save(grant=grant['id'])
    released(s)
    print('PASS approved cards', CARDS, 'no GPU consumed. Available', free_cards(s))


def register(s, task):
    row = t.check(s, task)
    spec = row['spec']
    if DDP:
        ddp_trial.check_job(row, check)
    for name in ('project_source', 'input_source'):
        check(spec.get(name) == ('exchange' if EXCHANGE else None), 'wrong source drive')
    check(spec['script'] == 'train.py' and spec['args'] == ['ok', g.state['proof']] and
          spec['cpu'] == 1 and spec['minutes'] == 5 and spec['memory_gib'] == 2 and
          spec['requirements'] and spec['input'] == t.trial_input(NESTED), 'wrong QA task')
    check(not g.state['tasks'] or g.state['tasks'] == {task:'ok'}, 'duplicate submit')
    g.save(tasks={task:'ok'}, last=task)


def discover(s):
    state = g.state
    requests = api(s, P + '/requests?limit=12')['items']
    matches = [r for r in requests if r['reason'] == state['why']]
    check(len(matches) <= 1, 'multiple matching requests')
    if matches:
        row = own_request(s, matches[0]['id'])
        check(row['id'] == state.get('request',row['id']), 'request changed')
        g.save(request=row['id'])
        if row['status'] == 'APPROVED' and 'grant' not in state:
            g.save(grant=own_grant(s)['id'])
    jobs = [r for r in api(s,t.jobs)['items'] if r['spec']['project'] == g.name]
    check(len(jobs) <= 1, 'multiple matching jobs')
    if jobs:
        register(s, jobs[0]['id'])
    print('QA request', bool(matches), 'grant', bool(state.get('grant')), 'task',
          jobs[0]['status'] if jobs else 'not sent')

def browser(s, preview, *, picker_only=False, cloud_cookies=None):
    state = g.state
    check(state.get('installed') and not state.get('clean') and not state.get('revoked'), 'need prepared project')
    if EXCHANGE and cloud_cookies is None:
        return cloud_sample.with_browser(t, lambda cookies: browser(
            s, preview, picker_only=picker_only, cloud_cookies=cookies))
    discover(s)
    check(not state.get('tasks') and not state.get('attempted') or
          (state.get('request') and not state.get('tasks')), 'first check the original submission')
    released(s)
    if EXCHANGE:
        check(not state.get('wid') and not workspace_pods(), 'CPU workspace in use')
    else:
        check(t.ws.check_item(api(s, t.ws.path(state)), state)['status'] == 'stopped', 'unexpected CPU workspace')
    free_cards(s)
    if 'request' in state and not picker_only:
        approve(s)
    cookies = [dict(name=c.name, value=c.value, url=t.auth.base, secure=True, httpOnly=c.has_nonstandard_attr('HttpOnly'))
               for c in s.cookies if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
    payload = dict(cookies=cookies + (cloud_cookies or []), pickerOnly=picker_only,
                   owner=QA, why=state['why'], project=g.name, proof=state['proof'],
                   preview=preview, request=state.get('request'), allowance=state.get('grant'))
    cmd = ['node', Path(__file__).with_name('request.cjs')]
    if EXCHANGE:
        cmd.append('--ddp' if DDP else '--exchange')
    elif NESTED:
        cmd.append('--capacity' if CAPACITY else '--project-input')
    proc = sp.Popen(cmd, cwd=ROOT, stdin=sp.PIPE, stdout=sp.PIPE, text=True)

    def timeout(*_):
        raise RuntimeError('browser timeout, check existing request')
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(125)
    try:
        if not picker_only:
            g.save(attempted=True)
        print(json.dumps(payload), file=proc.stdin, flush=True)
        for line in proc.stdout:
            step, _, key = line.strip().partition(' ')
            if step == 'REQUEST':
                check(not picker_only, 'read-only check')
                check(not state.get('request') and str(uuid.UUID(key)) == key, 'unexpected request ID')
                g.save(request=key)
                check(own_request(s,key)['status'] == 'PENDING', 'not pending')
            elif step == 'READY':
                check(not picker_only, 'read-only check')
                check(key == state['request'] and not state.get('grant'), 'invalid handoff')
                approve(s)
                print(json.dumps({'approved':key}), file=proc.stdin, flush=True)
            elif step == 'JOB':
                check(not picker_only, 'read-only check')
                register(s, key)
                print('PASS submitted one 5 minute maximum training task')
            else:
                print(line.strip())
        check(proc.wait(timeout=6) == 0 and (picker_only or state.get('last')), 'browser run incomplete, inspect original request')
    finally:
        signal.alarm(0)
        proc.stdin.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=12)


def retire(s):
    key = g.state['request']
    row = own_request(s, key)
    check(row['status'] == 'APPROVED', 'wrong request')
    if not g.state.get('revoked'):
        grant = own_grant(s)
        if grant['state'] == 'ACTIVE':
            with t.operator() as admin:
                t.revoke(admin)
        else:
            check(grant['state'] in ('EXPIRED', 'REVOKED'), 'unexpected grant state')
            g.save(revoked=True)
    check(not any(r['id'] == g.state['grant'] and r['state'] == 'ACTIVE' for r in identity(s)['grants']), 'still active')
    print('PASS temporary grant retired without changing basic limits')


def finish(s):
    state = g.state
    discover(s)
    task = state['last']
    check(state['tasks'] == {task:'ok'}, 'wrong trial')
    if not state.get('independent'):
        check(not workspace_pods(), 'CPU workspace still running')
        def observe(job):
            if job['status'] != 'running':
                return False
            if CAPACITY:
                usage = api(s, P+'/me')['usage']
                sample = [usage[k]['gpu_standard'] for k in ('usage', 'reserved')] + [free_cards(s)]
                g.save(capacity_samples=state.get('capacity_samples', []) + [sample])
                print('Observed GPU usage, reserved, standard available', sample)
            if state.get('card_checked'):
                return False
            pods = g.get('pods', '-n',t.w.ns,'-l','app=lab-training')['items']
            if len(pods)==1:
                pod=pods[0]
                check(pod['metadata']['name'].startswith('lab-train-'+task+'-') and
                      pod['spec']['containers'][0]['resources']['limits']['nvidia.com/gpu']==str(CARDS), 'unexpected Pod')
                if DDP:
                    check(job['placement']['confirmed'] and pod['spec']['nodeName'] == job['placement']['node']
                          and pod['spec']['containers'][0]['resources']['requests']['nvidia.com/gpu'] == '2',
                          'pair on wrong node')
                if NESTED:
                    mounts = {item['mountPath']: item for item in pod['spec']['containers'][0]['volumeMounts']}
                    for dest in ('/input', '/run/lab/project/' + t.relative_sample):
                        m = mounts[dest]
                        drive, prefix = ('exchange', 'files/') if EXCHANGE else ('home', '')
                        check(m['readOnly'] and m['name']==drive and m['subPath']==prefix+t.trial_input(True),
                              'wrong input mount')
                    if EXCHANGE:
                        check('/exchange' not in mounts, 'unexpected entire exchange volume')
                    print('PASS relative and /input use the same read-only subdirectory')
                check(not workspace_pods(), 'workspace start')
                g.save(card_checked=True)
                print('PASS T4 cards', CARDS, 'under temporary grant, CPU stopped, available',free_cards(s))
            return False
        job = t.wait(s, task, observe)
        check(job['status']=='succeeded' and 'R58_FINISHED ok' in job.get('log_tail',''), 'training did not succeed')
        if DDP:
            ddp_trial.check_job(job, check)
        if NESTED:
            check('R69_RELATIVE_PASS' in job.get('log_tail',''), 'relative path failed')
        for _ in range(55):
            if not workspace_pods() and t.ws.clean(s):
                print('PASS no workspace pod, usage and reservations zero')
                break
            time.sleep(2)
        else:
            raise RuntimeError('release pending')
        released(s)
        identity(s)
        g.save(independent=True)
    retire(s)
    if not state.get('clean'):
        if EXCHANGE and not state.get('wid'):
            t.setup_cpu(s)
        status = t.ws.check_item(api(s,t.ws.path(state)),state)['status']
        if status == 'stopped':
            t.ws.transition(s,state,'start')
        else:
            check(status == 'running', 'unexpected status')
        t.validate(s, t.check(s,task), 'ok')
    if EXCHANGE and not state.get('cloud_removed'):
        cloud_sample.sample(t, cleanup=True, script=trial_project())
    t.cleanup_cpu(s,'ok',nested=NESTED,exchange=EXCHANGE,expected_entrypoint=trial_project())
    if NESTED:
        print('PASS original proof intact, data mount point empty, no extra copies')
    check(not any(x['id']==state['wid'] for x in api(s,'/api/v2/workspaces?q=owner:me')['workspaces']), 'temporary workspace')
    identity(s)
    released(s)
    available = free_cards(s)
    print('PASS verified output, project and input removed, original workspace stopped, available', available)
    if CAPACITY:
        # Evaluate samples after cleanup so a capacity discrepancy never strands the grant.
        samples = state.get('capacity_samples', [])
        charged = [CARDS, 0, 4-CARDS]
        check(state['available'] == available == 4 and state.get('card_checked') and charged in samples
              and all(v == charged or v == [0,0,4] for v in samples), 'check capacity samples and activity')
        print('PASS observed', CARDS, 'charged and', 4-CARDS, 'available, then all four released')


def main():
    os.umask(0o077)
    args = sys.argv[2:] if NESTED else sys.argv[1:]
    check(len(args) in (1,2) and t.svc.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud', 'scope')
    mode = args[0]
    check(mode in ('prepare','run','status','finish') or (EXCHANGE and mode == 'pick'), 'mode')
    preview = str(Path(args[1]).resolve(strict=True)) if len(args) == 2 else None
    if preview:
        check(mode in ('run', 'pick') and Path(preview).is_relative_to(OUT), 'preview')
    OUT.mkdir(mode=0o700,exist_ok=True)
    t.store = OUT / 'trial.json'
    with ExitStack() as stack:
        for file in (t.folder/'trial.lock', ROOT/'target/r59/browser/lock'):
            guard = stack.enter_context(file.open('a'))
            fcntl.flock(guard, fcntl.LOCK_NB | fcntl.LOCK_EX)
        if EXCHANGE and mode == 'prepare':
            cloud_sample.archive_completed(t.store)
        target = TEMPLATES['lab-cpu-small'] if EXCHANGE else None
        t.init('setup' if mode=='prepare' else mode, current_cpu=True, expected_cpu=target)
        with t.w.login(t.w.a) as s:
            s.headers['X-CSRF-Token'] = t.w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
            identity(s)
            if mode == 'prepare':
                prepare(s)
            if mode == 'status':
                discover(s)
            if mode == 'pick':
                browser(s, preview, picker_only=True)
            if mode == 'run':
                browser(s, preview)
            if mode in ('run','finish'):
                finish(s)


if __name__ == '__main__':
    main()
