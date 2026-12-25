"""Verify project uploads, exact private volumes and retained contents via the new student."""

import student_disks as disks
from trial_account import (
    API,
    CLOUD,
    LAB,
    NC,
    PRIVATE,
    change,
    check,
    choices,
    get,
    portal,
    private_file,
    row,
    show,
    student_cloud,
    student_identity,
    sync,
    uid,
)

EXPERIMENT, PROJECTS, RESULTS = '我的实验文件', '我的项目', '训练结果'


def project(data):
    return 'r79-' + data['proof']


def train_code(data):
    return f"""from pathlib import Path
import torch
torch.manual_seed(79)
assert torch.cuda.is_available() and torch.cuda.device_count() == 1
assert 'T4' in torch.cuda.get_device_name(0)
x = torch.linspace(-1, 1, 1024, device='cuda').view(-1, 1)
model = torch.nn.Linear(1, 1).cuda()
opt = torch.optim.SGD(model.parameters(), lr=0.2)
for i in range(80):
    opt.zero_grad()
    loss = ((model(x) - 3*x - 1)**2).mean()
    loss.backward()
    opt.step()
assert loss.item() < 1e-6
Path("proof.txt").write_text("{data['proof']}")
print('R79_TRAINED')
""".encode()


def assert_plan(session, data, expected):
    current = row(session, data)
    show(current)
    check(
        current['stage'] == 'ready'
        and not current.get('retirement')
        and not current['storage_busy']
        and not current['busy']
        and current['settings'] == expected
    )
    observed = current['observed']
    check(
        observed['training'] == bool(expected['gpus'])
        and observed['projects'] == expected['projects']
        and observed['exchange'] == expected['exchange']
        and observed.get('advisors', []) == expected['advisors']
    )
    status = student_cloud.cloud(student_cloud.operator(student_identity.links()), data['idp_user_id'])
    check(
        status['exists']
        and status['active']
        and sorted(map(student_cloud.advisor_key, status['advisors'])) == expected['advisors']
    )
    print('PASS administrator plan and live Nextcloud advisor list')


def handles(data, *, first=False, active=False):
    owner = uid(data['coder_user_id'])
    ns = 'coder-u-' + owner
    meta = get('namespace', ns)['metadata']
    check(meta['labels'][LAB + 'owner-id'] == owner)
    sid = data.get('storage_id')
    if first:
        current = meta['annotations'][LAB + 'exchange-storage-id']
        check(disks.STORAGE.fullmatch(current) and (not sid or sid == current))
        sid = current
        data['storage_id'] = sid
    check(disks.STORAGE.fullmatch(sid))
    for kind, name, size, group in [
        ('home', 'home-' + owner.replace('-', ''), 20, 'coder-home'),
        ('exchange', 'exchange-' + sid, 10, 'lab-exchange'),
    ]:
        field = kind + '_handle'
        check(first or field in data)
        handle = disks.retained(owner, name, kind, data.get(field))
        volume = get('volumes.longhorn.io', handle, 'longhorn-system')
        labels = volume['metadata']['labels']
        check(volume['spec']['size'] == str(size << 30) and not volume['metadata'].get('deletionTimestamp'))
        check(
            volume['status']['robustness'] == 'healthy'
            if active
            else volume['status']['state'] in ('detached', 'detaching')
            or volume['status']['robustness'] == 'healthy'
        )
        protected = labels.get('recurring-job-group.longhorn.io/' + group) == 'enabled'
        if kind == 'exchange' or data.get('graduated'):
            check(protected and volume['spec']['backupTargetName'] == 'nas-main')
        print(
            'PASS retained',
            kind,
            size,
            'GiB, state',
            volume['status']['state'],
            'daily membership',
            protected,
        )
        data[field] = handle
    if first:
        private_file(PRIVATE, data)


def access(data, expected):
    with portal.login(data) as student:

        def read(path):
            return portal.api(student, API + path)

        limits = read('/me')['usage']['limits']
        cap = read('/training/capabilities')
        props = read('/me/storage-access')
        check(
            limits['gpu_standard'] == expected['gpus']
            and limits['gpu_premium'] == 0
            and cap['enabled'] == bool(expected['gpus'])
        )
        check(
            props['exchange_bytes'] == (10 << 30 if expected['exchange'] else 0)
            and props.get('projects', False) == expected['projects']
            and props.get('cloud_exchange', False) == expected['exchange']
        )
        if not expected['gpus']:
            check(
                student.get(
                    portal.base + API + '/training/jobs', timeout=15, allow_redirects=False
                ).status_code
                == 404
            )
        print('PASS student quota, GPU task access and storage API')


def visit(data, inspect):
    def verify(session, profile):
        check(
            profile['id'] == student_cloud.mapped(data['idp_user_id'])
            and profile['groups'] == [CLOUD['student']]
        )
        session.headers['requesttoken'] = session.get(NC + '/csrftoken', timeout=15).json()['token']
        session.headers['X-Requested-With'] = 'XMLHttpRequest'
        inspect(session, profile['id'])

    check(portal.nc['login'](data, 1, NC + '/apps/user_oidc/code', verify) is not None)


def paths(session, cloud_id, expected):
    for folder, enabled, write in [
        (EXPERIMENT, expected['exchange'], True),
        (PROJECTS, expected['projects'], True),
        (RESULTS, expected['projects'], False),
    ]:
        status, perms = CLOUD['props'](session, cloud_id, folder)
        print(folder, 'HTTP', status, 'permissions', perms)
        if enabled:
            check(
                status == 207
                and perms
                and 'S' not in perms
                and (folder == EXPERIMENT or 'D' not in perms)
                and ('C' in perms) == write
                and (write or not set('WKNV').intersection(perms))
            )
        else:
            check(status == 404)


def url(cloud_id):
    return NC + '/remote.php/dav/files/' + cloud_id + '/'


def marker(session, link, content, create=False):
    response = session.get(link, timeout=35, allow_redirects=False)
    if response.status_code == 404 and create:
        created = session.put(
            link, headers={'If-None-Match': '*'}, data=content, timeout=35, allow_redirects=False
        )
        print('Upload HTTP', created.status_code)
        check(created.status_code == 201)
        response = session.get(link, timeout=35, allow_redirects=False)
    if response.status_code != 200:
        print('Download HTTP', response.status_code)
    check(response.status_code == 200 and response.content == content)


def files(data, expected, create=False, results=False):
    def inspect(session, cloud_id):
        paths(session, cloud_id, expected)
        base = url(cloud_id)
        name = project(data)
        probe = data['proof'].encode()
        marker(session, base + name + '.txt', probe, create)
        if expected['exchange']:
            marker(session, base + EXPERIMENT + '/' + name + '.txt', probe, create)
        if expected['projects']:
            project_dir = PROJECTS + '/' + name
            if create and CLOUD['props'](session, cloud_id, project_dir)[0] == 404:
                response = session.request('MKCOL', base + project_dir, timeout=25, allow_redirects=False)
                print('Create project HTTP', response.status_code)
                check(response.status_code == 201)
            check(CLOUD['props'](session, cloud_id, project_dir)[0] == 207)
            marker(session, base + project_dir + '/train.py', train_code(data), create)
            if results:
                marker(session, base + RESULTS + '/' + uid(data['task']) + '/proof.txt', probe)
        print('PASS personal file, selected mounts and matching bytes')

    visit(data, inspect)


def settings(data, step):
    if step == 'partial':
        return choices(data, projects=False, teacher=False)
    if step == 'off':
        return choices(data, gpus=0, exchange=False, projects=False, teacher=False)
    check(step in ('on', 'reopen'))
    return choices(data)


def exercise(session, data, step):
    desired = settings(data, step)
    if step != 'on':
        check(data.get('busy') and data.get('gpu') and not data.get('graduated'))
        if step == 'off':
            check(data.get('partial'))
        if step == 'reopen':
            check(data.get('off'))
        change(
            session,
            data,
            'save',
            gpus=desired['gpus'],
            exchange=desired['exchange'],
            projects=desired['projects'],
            teacher=bool(desired['advisors']),
        )
        sync(session, data)
    assert_plan(session, data, desired)
    handles(data, first=step == 'on', active=desired['projects'])
    access(data, desired)
    files(data, desired, create=step == 'on', results=step == 'reopen')
    if step == 'on':
        data.update(advisors=True, exchange=True, projects=True)
    elif step == 'reopen':
        data.update(reopened=True)
    else:
        data[step] = True
    private_file(PRIVATE, data)
    print('PASS real student access', step)
