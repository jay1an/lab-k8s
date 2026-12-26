"""Ordered, reversible release of student enrollment and GPU training.

Only adjacent steps are allowed. Disable the admission flag before reverting
the Policy binary, and wait for all training to drain before either downgrade.
No change to account scopes, existing Pod images, limits or disk sizes.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import subprocess
import sys

OPS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(OPS / 'r71'), str(OPS)]
import readiness
from release_inventory import check_growth
import training_catalog
import service_compatibility as compatibility
from maintenance_lock import maintenance
from versions import (CATALOG, ENROLL, FLAG, FORWARD, HARDWARE, MANAGED, MEMBER_V2_API, STATES,
                      TEMPLATES, WEB, requires_empty_roster, training_source, transition)
sys.path.insert(0, str(OPS / 'r58'))
import services as svc
from services import current, k, members, ns, policy, require, runtime, versionKey
from r74.academic import roster_rows
from r77.mounts import member_mount
from r79 import student_access

DIRECTORY = OPS.parents[1] / 'target/r71'


def read(*args):
    return json.loads(k('get', *args, '-o', 'json'))


def setting(template, name):
    container, = template['spec']['containers']
    values = [item['value'] for item in container['env'] if item['name'] == name]
    require(len(values) <= 1, 'duplicate setting ' + name)
    return values[0] if values else None


ACADEMIC = 'lab-academic-navigation'
ROLE_VOLUME = dict(name=ACADEMIC, configMap=dict(name=ACADEMIC, optional=True, defaultMode=420))
ROLE_MOUNT = dict(name=ACADEMIC, readOnly=True, mountPath='/etc/lab-academic')


def role_mount(template, enabled, *, change=False):
    spec = template['spec']
    for entries, item in ((spec['volumes'], ROLE_VOLUME),
                          (spec['containers'][0]['volumeMounts'], ROLE_MOUNT)):
        if change:
            if enabled:
                entries.append(copy.deepcopy(item))
            else:
                entries.remove(item)
        selected = [x for x in entries if x['name'] == ACADEMIC or x.get('mountPath') == '/etc/lab-academic']
        require(selected == ([item] if enabled else []), 'navigation projection drift')


def step(templates):
    controls = templates[runtime]
    api = templates[policy]
    for app, template in templates.items():
        require(setting(template, svc.scope[app]) == ','.join(members), 'training owner scope drift')
    require(setting(controls, 'LAB_RUNTIME_HOME_GRACE_OWNERS') == ','.join(members), 'storage scope drift')
    require(setting(api, 'LAB_POLICY_EXCHANGE_ENABLED') == 'true', 'exchange not enabled')
    require(setting(api, 'LAB_POLICY_GPU_REFRESH_INTERVAL') == '10', 'inventory refresh changed')
    trial = any(item['name'] == student_access.PILOT_ENV for item in api['spec']['containers'][0]['env'])
    for name, state in STATES.items():
        if state.trial != trial:
            continue
        if all(t['metadata']['annotations'][versionKey] == state.binary(app).digest for app, t in templates.items()):
            if (setting(api, FLAG) == ('true' if state.enabled else None) and
                    setting(api, HARDWARE) == ('true' if state.hardware else None) and
                    setting(controls, MANAGED) == ('true' if state.manages_students else None) and
                    setting(controls, WEB) == ('true' if state.web else None) and
                    setting(api, ENROLL) == ('true' if state.enrollment else None)):
                role_mount(api, state.academic)
                member_mount(api, state.members)
                student_access.sync_mount(api, state.services, pilot=state.trial)
                return name
    raise RuntimeError('unrecognized pair of service versions or flag')


def both():
    return {app: current(ns[app], app) for app in (runtime, policy)}


def preflight():
    require(k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'cluster context')
    priority = read('priorityclass', 'lab-batch')
    require(priority['value'] == -10 and priority['preemptionPolicy'] == 'Never', 'batch priority changed')
    nodes = read('nodes')['items']
    ready = {n['metadata']['name'] for n in nodes if
             any(c['type'] == 'Ready' and c['status'] == 'True' for c in n['status']['conditions'])}
    require(({'lab-control-01', 'lab-control-02'} | readiness.COMPUTE) <= ready, 'node unavailable')
    # 02 is intentionally reserved for pinned platform services. It rejects
    # unpinned workloads even while healthy. Never uncordon it to deploy.
    blocked = {n['metadata']['name'] for n in nodes if n['spec'].get('unschedulable')}
    require(not blocked.intersection({'lab-control-01'} | readiness.COMPUTE), 'node cordoned')
    if 'lab-control-02' in blocked:
        template = current(ns[policy], policy)['spec']
        tolerations = {x['key'] for x in template['tolerations'] if x.get('effect') == 'NoSchedule'}
        require(template['nodeSelector'].get('kubernetes.io/hostname') == 'lab-control-02' and
                {'lab.example/reserved', 'node.kubernetes.io/unschedulable'} <= tolerations, 'reserved node policy')
    return bindings()


def enrollment_ready(templates, *, check_accounts=True):
    check = readiness
    prereqs = (
        check.home_class(read('sc', check.HOME_CLASS)),
        check.initializer(read('nodes')['items'], setting(templates[runtime], 'LAB_HOME_INIT_IMAGE')),
        check.home_disks(read('nodes.longhorn.io', '-n', 'longhorn-system')['items']),
        check.index_ready(read('endpointslices', '-n', check.INDEX)['items']),
    )
    for item in prereqs:
        require(item.ok, item.problem)
        print('PASS', item.title)
    spec = templates[policy]['spec']
    require(any(v['name'] == CATALOG and v.get('configMap', {}).get('name') == CATALOG
                for v in spec['volumes']) and any(
                    m['mountPath'] == '/etc/lab-images' and m['name'] == CATALOG and m.get('readOnly')
                    for m in spec['containers'][0]['volumeMounts']), 'new workspace catalog not mounted')
    if check_accounts:
        with svc.tpl.w.login(svc.tpl.w.a) as session:
            verify_templates(session)
        svc.pin.verify(TEMPLATES)


def verify_templates(session):
    for name, version in TEMPLATES.items():
        template = svc.tpl.w.api(session, '/api/v2/templates/' + svc.tpl.r.old[name]['template_id'])
        require(template['name'] == name and template['active_version_id'] == version,
                'template activation required before enrollment')


def bindings():
    snapshot = {}
    for owner in members:
        namespace = 'coder-u-' + owner
        claims = read('pvc', '-n', namespace)['items']
        snapshot[owner] = {'hard': read('quota', 'lab-runtime-budget', '-n', namespace)['spec']['hard']}
        for kind in ('home', 'exchange'):
            claim, = [p for p in claims if p['spec'].get('storageClassName') == 'lab-' + kind + '-longhorn']
            meta, spec = claim['metadata'], claim['spec']
            require(meta['labels']['lab.example/owner-id'] == owner and not meta.get('deletionTimestamp') and
                    spec['accessModes'] == ['ReadWriteMany'] and spec['volumeName'] == 'pvc-' + meta['uid'] and
                    claim['status']['phase'] == 'Bound', 'claim drift')
            snapshot[owner][kind] = (meta['uid'], spec['resources'], claim['status']['capacity'])
    print('PASS verified claims and quotas for', len(members), 'owners')
    return snapshot


def verify_api(state, *, idle=False, require_empty=False, check_accounts=False, leaving_members=False, leaving_services=False):
    """Read only assignment metadata and status. Do not display commands or logs."""
    identity = svc.p.identity
    base = svc.p.platform
    actors = [svc.tpl.w.a] + [a for a, _ in identity.cloud['accounts']() if a['username'] in ('r22a', 'r22b', 'r8-admin')]
    require(len(actors) == 4 and {a['coder_user_id'] for a in actors if a['username'] != 'r8-admin'} ==
            set(members), 'unexpected test identities')
    # Authenticate once per actor for all checks in a pass. Do not retain
    # credentials or share a login between accounts or across the rollout.
    if check_accounts:
        catalog = svc.pin.catalog
        expected = catalog.public_items(catalog.catalog(TEMPLATES))
    for actor in actors:
        owner = actor['coder_user_id']
        enabled = owner in members
        with svc.tpl.w.login(actor) as session:
            def get(path):
                return identity.api(session, base + path)

            subject = get('/me')['subject']
            require(subject['coder_user_id'] == owner, 'unexpected owner')
            if state.academic and owner == svc.owner:
                require(subject.get('academic_role') == 'student', 'navigation projection missing for QA')
            if check_accounts:
                if owner == svc.owner:
                    verify_templates(session)
                svc.pin.verify_actor(actor, session, expected)
            if state.members:
                response = session.get(identity.base + base + '/admin/members', timeout=12, allow_redirects=False)
                if actor['username'] == 'r8-admin':
                    require(response.status_code == 200, 'member directory unavailable')
                    result = response.json()
                    require(result['enabled'] and {p['key'] for p in result['profiles']} == {'starter','research'},
                            'member setup unavailable')
                    if state.member_names:
                        compatibility.verify_member_rows(result['items'])
                    if state.services:
                        directory = result['services']
                        require(directory['advisors_available'] and isinstance(directory['advisors'], list) and
                                isinstance(directory['students'], list), 'student services unavailable')
                        if state.per_task_training:
                            compatibility.verify_directory(directory)
                        if leaving_services:
                            require(not directory['students'], 'keep student services for registered accounts')
                        print('PASS student services, verified advisor directory', len(directory['advisors']))
                    if state.api == MEMBER_V2_API or state.services:
                        roster = [row['subject'] for row in roster_rows(get)
                                  if row['subject']['coder_user_id'] == owner]
                        details = get('/admin/users/' + owner)
                        if state.managed_gpu_access:
                            require(details.get('gpu_access_managed') is False,
                                    'platform administrator should not have a student GPU plan')
                        detail = details['subject']
                        require(len(roster) == 1 and detail['coder_user_id'] == owner and
                                all(row.get('is_admin') is True for row in (subject, roster[0], detail)),
                                'inconsistent platform administrator status')
                        print('PASS session, roster and member detail agree on platform administrator')
                    if leaving_members:
                        # The previous binary cannot resume a registration or
                        # honor a pending choice of student plan at first login.
                        require(all(row['stage']=='linked' for row in result['items']),
                                'finish pending registrations before downgrading member management')
                else:
                    require(response.status_code == 403, 'student must not receive the registration list')
            if state.supports_students:
                suffix = '/admin/users/' + svc.owner + '/onboarding'
                if actor['username'] == 'r8-admin':
                    require(get(suffix) == dict(stage='blocked', reason='existing_setup'),
                            'existing QA account must not be re-enrolled')
                    if require_empty:
                        users = get('/admin/users?limit=100')
                        require(users['items'] and not users.get('next_cursor'), 'cannot verify entire roster')
                        for user in users['items']:
                            uid = user['subject']['coder_user_id']
                            setup = get('/admin/users/' + uid + '/onboarding')
                            require(not setup.get('profile'), 'keep the enrolled CPU accounts managed')
                else:
                    r = session.get(identity.base + base + suffix, timeout=12, allow_redirects=False)
                    require(r.status_code == 403, 'student must not receive setup information')
            caps = get('/training/capabilities')
            require(caps['enabled'] is enabled and caps.get('exchange', False) is (enabled and state.enabled),
                    'training capabilities changed')
            require(('profiles' in caps) is (enabled and state.hardware), 'unexpected GPU selection scope')
            if enabled and state.hardware:
                require(training_catalog.matches(caps, training_source(state.api)), 'uncertified training profile')
            access = get('/me/storage-access')
            require(access['exchange_bytes'] == (10 << 30 if enabled else 0) and
                    access['datasets'] is (actor['username'] in ('r22a', 'r22b')) and
                    access['models'] is access['datasets'], 'unexpected storage access')
            if state.per_task_training:
                require(access.get('cloud_exchange') is enabled and access.get('projects') is enabled,
                        'unexpected legacy drive projection')
                require(caps.get('examples', []) == (['linear'] if enabled else []),
                        'unexpected training examples')
            if owner == svc.owner:
                require(get('/gpu-types')['tiers']['standard'].get('available') is not None, 'GPU inventory stale')
                get('/workspaces')
                get('/resources/snapshot')
            r = session.get(identity.base + base + '/training/jobs?limit=1', timeout=12, allow_redirects=False)
            require(r.status_code == (200 if enabled else 404), 'training history scope')
            if enabled:
                records = r.json()['items']
                require(len(records) <= 1 and all(not ({'owner_id', 'exchange_ref', 'log_tail'} & row.keys())
                                                  for row in records), 'training history shape')
                if idle:
                    require(all(row['status'] in ('succeeded', 'failed', 'timed_out', 'cancelled') for row in records),
                            'wait for queued or active tasks')
    if idle:
        for kind in ('jobs', 'pods'):
            require(not read(kind, '-A', '-l', 'lab.example/training-id')['items'], 'wait for task cleanup')
    print('PASS portal APIs, training and volume scopes, exchange admission', state.enabled, 'checked idle', idle)


def verify(name, baseline):
    state = STATES[name]
    templates = both()
    require(step(templates) == name, 'unexpected release')
    if state.services:
        student_access.ensure(k, 'verify')
    if state.daily_homes and state.enrollment:
        verify_daily(templates[runtime])
    if state.enrollment:
        enrollment_ready(templates, check_accounts=False)
    svc.runtime_health(state.controller.digest)
    if state.per_task_training and state.project_volumes:
        from r79.consumer import runtime_transition
        runtime_transition(state.controller.digest, 'verify')
    svc.gateway_ready(state.api.digest)
    if state.independent_requests:
        compatibility.verify_requests(k)
    if state.member_names:
        compatibility.verify_member_schema(k)
    verify_api(state, check_accounts=state.enrollment)
    require(bindings() == baseline, 'storage or quota changed')
    print('PASS verified step', name)


def verify_daily(template):
    for key in ('LAB_HOME_BACKUP_OBSERVE_ENABLED', 'LAB_HOME_BACKUP_OBSERVE_DAILY'):
        require(setting(template, key) == '1', 'shared backup reporting is off')
    scope = setting(template, 'LAB_HOME_BACKUP_OBSERVE_OWNERS')
    require(scope and set(members).issubset(scope.split(',')), 'existing daily reporting scope changed')
    job = read('recurringjobs.longhorn.io', 'coder-home-daily', '-n', 'longhorn-system')
    cron = read('cronjob', 'coder-home-daily', '-n', 'longhorn-system')
    check = readiness.home_daily(job, cron)
    require(check.ok, check.problem)
    print('PASS existing daily Home group and observer settings')


def toggle(env, key, enable):
    entry = dict(name=key, value='true')
    if enable:
        require(not any(item['name'] == key for item in env), 'duplicate flag')
        env.append(entry)
    else:
        env.remove(entry)


def expected_bindings(baseline, left, right):
    """Only the per-service CPU limit changes, never its request or any PVC."""
    if left.dav_burst == right.dav_burst:
        return baseline
    expected = copy.deepcopy(baseline)
    if left.dav_burst:
        for kind in ('deployments', 'pods'):
            for obj in read(kind, '-A', '-l', 'app=lab-exchange-dav')['items']:
                spec = obj['spec'] if kind == 'pods' else obj['spec']['template']['spec']
                container, = spec['containers']
                require(container['resources']['limits']['cpu'] == '250m', 'restore DAV limits before downgrade')
    for owner, data in expected.items():
        meta = read('namespace', 'coder-u-' + owner)['metadata']
        require(meta['annotations']['lab.example/exchange-phase'] == 'ready', 'exchange phase changed')
        raw = data['hard']['limits.cpu']
        milli = int(raw[:-1]) if raw.endswith('m') else int(raw) * 1000
        milli += 750 if right.dav_burst else -750
        data['hard']['limits.cpu'] = f'{milli}m' if milli % 1000 else str(milli // 1000)
    return expected


def require_legacy_dav():
    # Stop a rollback while any owner still depends on the new admission path.
    # Zero-replica history also participates in accounting. A legacy controller
    # cannot attribute a template that contains the Home mount.
    for kind in ('deployments', 'replicasets', 'pods'):
        for item in read(kind, '-A', '-l', 'app=lab-exchange-dav')['items']:
            spec = item['spec'] if kind == 'pods' else item['spec']['template']['spec']
            require(not spec.get('initContainers') and len(spec['volumes']) == 3,
                    'disable Cloud views, restore DAV and retire inactive DAV history before downgrade')


def run(action, target):
    baseline = preflight()
    templates = both()
    start = step(templates)
    print('Current release step', start)
    if action == 'verify':
        require(not target or target == start, 'unexpected release')
        return verify(start, baseline)
    require(target, 'specify the intended step')
    if target == start:
        return verify(start, baseline)
    app = transition(start, target)
    old = templates[app]
    left, right = STATES[start], STATES[target]
    if right.hardware:
        require(training_catalog.compatible(training_source(right.api), training_source(right.controller)),
                'update the controller to support all published training environments first')
    previous, upcoming = left.binary(app), right.binary(app)
    if left.personal_views and not right.personal_views:
        require_legacy_dav()
    if right.daily_homes and right.enrollment:
        verify_daily(templates[runtime])
    if right.enrollment:
        enrollment_ready(templates, check_accounts=action != "release")
    if right.per_task_training and right.project_volumes:
        from r79.consumer import runtime_transition
        runtime_transition(right.controller.digest, 'check' if action != 'release' else 'verify')
    changing_flag = previous == upcoming
    dry = action == 'check'
    # Discover incompatible data even during a dry run, before staging a bundle.
    # The release checks again immediately before the write.
    compatibility.check_move(k, left, right)
    if right.member_names and not left.member_names:
        # Accounts without a name use an explicit handle. Only the new
        # paper directory keeps those accounts in draft-only mode.
        subprocess.run([sys.executable, '-IBu', OPS / 'cloud_release.py', 'installed'],
                       check=True, timeout=60)
    if right.services:
        student_access.ensure(k, action)
    if left.trial and right.services and not right.trial:
        student_access.require_acceptance(k, DIRECTORY.parent/'r79-operator')
    if changing_flag and left.trial != right.trial:
        new = copy.deepcopy(old)
        student_access.sync_mount(new, True, pilot=right.trial, change=True)
    elif changing_flag:
        new = copy.deepcopy(old)
        env = new['spec']['containers'][0]['env']
        changes = [(FLAG, left.enabled, right.enabled), (ENROLL, left.enrollment, right.enrollment),
                   (HARDWARE, left.hardware, right.hardware), (WEB, left.web, right.web)]
        change, = [(key, new_value) for key, value, new_value in changes if value != new_value]
        toggle(env, *change)
    else:
        bundle, actual, new, installed = svc.prepare(app, upcoming.source,
                                                    previous=previous.digest, digest=upcoming.digest)
        require(old == actual and installed == previous.digest and old['spec']['containers'] == new['spec']['containers'],
                'environment or service drift')
        if app == runtime and left.manages_students != right.manages_students:
            toggle(new['spec']['containers'][0]['env'], MANAGED, right.manages_students)
        if left.academic != right.academic:
            role_mount(new, right.academic, change=True)
        if left.members != right.members:
            member_mount(new, right.members, change=True)
            if right.members and action == 'release':
                subprocess.run([sys.executable, '-IBu', OPS / 'r77/directory.py', 'verify'], check=True, timeout=90)
        if app == policy and (left.services != right.services or left.trial != right.trial):
            student_access.sync_mount(new, right.services, pilot=right.trial, change=True)
        if (start, target) in FORWARD:
            check_growth(k, bundle.key, len(bundle.parts))
        bundle.install(dry=dry)
    require(step({**templates, app: new}) == target, 'candidate does not match target')

    expected = expected_bindings(baseline, left, right)

    def check():
        verify(target, expected)

    svc.deploy(ns[app], app, old, new, check, dry=True)
    if dry:
        return
    if not changing_flag:
        svc.smoke(app, bundle, new)
    if action == 'stage':
        if right.per_task_training and right.project_volumes:
            runtime_transition(right.controller.digest, 'stage')
        return
    if not changing_flag:
        subprocess.run([sys.executable, '-IB', OPS / 'platform-backup/check.py'], check=True, timeout=100)
    svc.gateway_ready(left.api.digest)
    svc.runtime_health(left.controller.digest)
    # Turning admission off never changes how accepted tasks are served.
    if not (changing_flag and (left.enabled > right.enabled or left.enrollment > right.enrollment or
                                 left.hardware > right.hardware)):
        verify_api(left, idle=True, require_empty=requires_empty_roster(left, right),
                   check_accounts=right.enrollment, leaving_members=left.members and not right.members,
                   leaving_services=left.services and not right.services)
    compatibility.check_move(k, left, right)
    require(templates == both() and bindings() == baseline, 'concurrent change')
    svc.deploy(ns[app], app, old, new, check,
               before_rollback=lambda: compatibility.check_move(k, right, left))
    print('PASS release', start, '->', target)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'stage', 'release', 'verify'))
    parser.add_argument('target', nargs='?', choices=list(STATES))
    args = parser.parse_args()
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    with maintenance(DIRECTORY / 'backend.lock'):
        run(args.action, args.target)
