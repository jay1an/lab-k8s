"""One bounded GPU run from the student's uploaded file, with an attempted busy graduation."""

import time
import uuid

from trial_account import API, PRIVATE, change, check, choices, get, portal, private_file, row, uid
from trial_storage import files, project

JOBS = API + '/training/jobs'
TERMINAL = ('succeeded', 'failed', 'cancelled', 'timed_out')


def job(student, data):
    info = portal.api(student, JOBS + '/' + uid(data['task']))
    check(
        info['id'] == data['task']
        and info['spec']['project'] == 'projects/' + project(data)
        and info['spec']['script'] == 'train.py'
        and info['output'] == 'LabRuns/' + info['id']
    )
    return info


def submit(student, data):
    if data.get('task'):
        return
    data.setdefault('key', str(uuid.uuid4()))
    private_file(PRIVATE, data)
    spec = dict(
        project='projects/' + project(data), script='train.py', args=[], minutes=3, cpu=1, memory_gib=2
    )

    def send():
        reply = student.post(
            portal.base + JOBS,
            json=spec,
            headers={'Idempotency-Key': uid(data['key'])},
            timeout=25,
            allow_redirects=False,
        )
        if reply.status_code != 201:
            info = reply.json() if 'json' in reply.headers.get('Content-Type', '') else {}
            print('HTTP', reply.status_code, info.get('code'), (info.get('details') or {}).get('reason'))
        check(reply.status_code == 201)
        return uid(reply.json()['id'])

    data['task'] = send()
    private_file(PRIVATE, data)
    check(data['task'] == send())
    print('PASS idempotent task submission with one GPU')


def verify_idle(student, data):
    usage = portal.api(student, API + '/me')['usage']
    for part in ('reserved', 'usage'):
        check(
            all(
                usage[part][k] == 0
                for k in ('cpu_millicores', 'memory_bytes', 'gpu_standard', 'gpu_premium')
            )
        )
    ns = 'coder-u-' + uid(data['coder_user_id'])
    check(not get('jobs', ns=ns)['items'])
    remaining = get('pods', ns=ns)['items']
    check(
        len(remaining) == 1
        and remaining[0]['metadata']['name'].startswith('exchange-dav-' + data['storage_id'] + '-')
    )
    print('PASS released resources, no training job or pod remains')


def exercise(session, data):
    check(data.get('advisors') and data.get('exchange') and data.get('projects') and not data.get('off'))
    plan = row(session, data)
    check(plan['stage'] == 'ready' and plan['settings'] == choices(data))
    with portal.login(data) as student:
        submit(student, data)
        if not data.get('busy'):
            check(job(student, data)['status'] not in TERMINAL)
            change(session, data, 'graduate', busy=True)
            data['busy'] = True
            private_file(PRIVATE, data)
            print('PASS active work refused graduation with no account change')
        last = None
        start = time.monotonic()
        while time.monotonic() - start < 360:
            item = job(student, data)
            current = (item['status'], item.get('reason'), item.get('exit_code'))
            if current != last:
                print(round(time.monotonic() - start, 1), 's', *current)
                last = current
            if item['status'] in TERMINAL:
                break
            time.sleep(2)
        check(
            item['status'] == 'succeeded'
            and item['exit_code'] == 0
            and 'R79_TRAINED' in item.get('log_tail', '')
        )
        check(not row(session, data)['busy'])
        verify_idle(student, data)
    files(data, choices(data), results=True)
    data['gpu'] = True
    private_file(PRIVATE, data)
    print('PASS real T4 PyTorch training and exact read-only output in Cloud')
