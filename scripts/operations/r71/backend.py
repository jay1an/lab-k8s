"""Ordered, reversible release of exchange training and CPU student setup.

Only adjacent steps are allowed. Disable the admission flag before reverting
the Policy binary, and wait for all training to drain before either downgrade.
No change to account scopes, existing Pod images, limits or disk sizes.
"""
import argparse
import copy
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS / 'r71'))
import readiness
from versions import CATALOG, TEMPLATES
sys.path.insert(0, str(OPS / 'r58'))
import services as svc
from services import current, k, members, ns, policy, require, runtime, versionKey

FLAG = 'LAB_POLICY_TRAINING_EXCHANGE'
MANAGED = 'LAB_RUNTIME_MANAGED_STUDENTS'
ENROLL = 'LAB_POLICY_STUDENT_ENROLLMENT'
SOURCE = 'd95b8a010b30fcddc6b3c35946c60bb218d38d38'
DIRECTORY = OPS.parents[1] / 'target/r71'


@dataclass(frozen=True)
class Version:
    source: str
    digest: str


@dataclass(frozen=True)
class State:
    controller: Version
    api: Version
    enabled: bool = False
    enrollment: bool = False

    def binary(self, app):
        return {runtime: self.controller, policy: self.api}[app]


LEGACY_CONTROLLER = Version('f22fb88928c64323ab6ba279b5a98f96ddac7f8e',
                            '5d2d186f0c9e45a750b3428d34fb8bd510fa23b97580f11e6c564db0ef94e684')
LEGACY_API = Version('8f6ed23e9f183f8e4834152e2e583f4711ff7602',
                     'd77fc9a8b6adf5dfa6477f966b8bf5224ecb55c04443c4d7564395b751fba057')
CONTROLLER = Version(SOURCE, 'dace523283003d343fb615f927dfa7a8eac8e37fe707445b4f0195f77d02a325')
API = Version(SOURCE, 'a65a80e8f8ea674b8bd1805222a7d60bf8b0e8e121a2173cd2c4a5acb5ff23c2')
ENROLL_SOURCE = 'd058b4f54cebda5976c696ad418d7f237a5b8595'
STUDENT_CONTROLLER = Version(ENROLL_SOURCE, '2ff008f337523dc31c3a9486a93aafde0fca3bf51ceb5e4e7008ff6270cd86f8')
STUDENT_API = Version(ENROLL_SOURCE, '5208c2fc7a6916f68fe7f214c0208f3603fe7c6d1ab6d4ceeb1fd5d8011439d1')
STATES = {
    'initial': State(LEGACY_CONTROLLER, LEGACY_API),
    'runtime': State(CONTROLLER, LEGACY_API),
    'policy': State(CONTROLLER, API),
    'enabled': State(CONTROLLER, API, True),
    'student-runtime': State(STUDENT_CONTROLLER, API, True),
    'student-api': State(STUDENT_CONTROLLER, STUDENT_API, True),
    'enrolled': State(STUDENT_CONTROLLER, STUDENT_API, True, True),
}


def read(*args):
    return json.loads(k('get', *args, '-o', 'json'))


def setting(template, name):
    container, = template['spec']['containers']
    values = [item['value'] for item in container['env'] if item['name'] == name]
    require(len(values) <= 1, 'duplicate setting ' + name)
    return values[0] if values else None


def step(templates):
    controls = templates[runtime]
    api = templates[policy]
    for app, template in templates.items():
        require(setting(template, svc.scope[app]) == ','.join(members), 'training owner scope drift')
    require(setting(controls, 'LAB_RUNTIME_HOME_GRACE_OWNERS') == ','.join(members), 'storage scope drift')
    require(setting(api, 'LAB_POLICY_EXCHANGE_ENABLED') == 'true', 'exchange not enabled')
    require(setting(api, 'LAB_POLICY_GPU_REFRESH_INTERVAL') == '10', 'inventory refresh changed')
    for name, state in STATES.items():
        if all(t['metadata']['annotations'][versionKey] == state.binary(app).digest for app, t in templates.items()):
            if (setting(api, FLAG) == ('true' if state.enabled else None) and
                    setting(controls, MANAGED) == ('true' if state.controller == STUDENT_CONTROLLER else None) and
                    setting(api, ENROLL) == ('true' if state.enrollment else None)):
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
    require({'lab-control-01', 'lab-control-02', 'lab-t4-01', 'lab-t4-02'} <= ready, 'node unavailable')
    # 02 is intentionally reserved for pinned platform services. It rejects
    # unpinned workloads even while healthy. Never uncordon it to deploy.
    blocked = {n['metadata']['name'] for n in nodes if n['spec'].get('unschedulable')}
    require(not blocked.intersection({'lab-control-01', 'lab-t4-01', 'lab-t4-02'}), 'node cordoned')
    if 'lab-control-02' in blocked:
        template = current(ns[policy], policy)['spec']
        tolerations = {x['key'] for x in template['tolerations'] if x.get('effect') == 'NoSchedule'}
        require(template['nodeSelector'].get('kubernetes.io/hostname') == 'lab-control-02' and
                {'lab.example/reserved', 'node.kubernetes.io/unschedulable'} <= tolerations, 'reserved node policy')
    return bindings()


def enrollment_ready(templates):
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
    api = svc.tpl.w
    with api.login(api.a) as session:
        for name, version in TEMPLATES.items():
            template = api.api(session, '/api/v2/templates/' + svc.tpl.r.old[name]['template_id'])
            require(template['name'] == name and template['active_version_id'] == version,
                    'template activation required before enrollment')
    svc.pin.verify(TEMPLATES)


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


def verify_api(state, *, idle=False, require_empty=False):
    """Read only assignment metadata and status. Do not display commands or logs."""
    identity = svc.p.identity
    base = svc.p.platform
    actors = [svc.tpl.w.a] + [a for a, _ in identity.cloud['accounts']() if a['username'] in ('r22a', 'r22b', 'r8-admin')]
    require(len(actors) == 4 and {a['coder_user_id'] for a in actors if a['username'] != 'r8-admin'} ==
            set(members), 'unexpected test identities')
    for actor in actors:
        owner = actor['coder_user_id']
        enabled = owner in members
        with svc.tpl.w.login(actor) as session:
            def get(path):
                return identity.api(session, base + path)

            require(get('/me')['subject']['coder_user_id'] == owner, 'unexpected owner')
            if state.api == STUDENT_API:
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
            access = get('/me/storage-access')
            require(access['exchange_bytes'] == (10 << 30 if enabled else 0) and
                    access['datasets'] is (actor['username'] in ('r22a', 'r22b')) and
                    access['models'] is access['datasets'], 'unexpected storage access')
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
    if state.enrollment:
        enrollment_ready(templates)
    svc.runtime_health(state.controller.digest)
    svc.gateway_ready(state.api.digest)
    verify_api(state)
    require(bindings() == baseline, 'storage or quota changed')
    print('PASS verified step', name)


def transition(before, after):
    names = list(STATES)
    require(abs(names.index(before) - names.index(after)) == 1, 'select the adjacent release step')
    left, right = STATES[before], STATES[after]
    return runtime if left.controller != right.controller else policy


def toggle(env, key, enable):
    entry = dict(name=key, value='true')
    if enable:
        require(not any(item['name'] == key for item in env), 'duplicate flag')
        env.append(entry)
    else:
        env.remove(entry)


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
    previous, upcoming = left.binary(app), right.binary(app)
    if right.enrollment:
        enrollment_ready(templates)
    changing_flag = previous == upcoming
    dry = action == 'check'
    if changing_flag:
        new = copy.deepcopy(old)
        env = new['spec']['containers'][0]['env']
        change = (FLAG, right.enabled) if left.enabled != right.enabled else (ENROLL, right.enrollment)
        toggle(env, *change)
    else:
        bundle, actual, new, installed = svc.prepare(app, upcoming.source,
                                                    previous=previous.digest, digest=upcoming.digest)
        require(old == actual and installed == previous.digest and old['spec']['containers'] == new['spec']['containers'],
                'environment or service drift')
        if app == runtime and STUDENT_CONTROLLER in (previous, upcoming):
            toggle(new['spec']['containers'][0]['env'], MANAGED, upcoming == STUDENT_CONTROLLER)
        bundle.install(dry=dry)
    require(step({**templates, app: new}) == target, 'candidate does not match target')

    def check():
        verify(target, baseline)

    svc.deploy(ns[app], app, old, new, check, dry=True)
    if dry:
        return
    if not changing_flag:
        svc.smoke(app, bundle, new)
    if action == 'stage':
        return
    if not changing_flag:
        subprocess.run([sys.executable, '-IB', OPS / 'platform-backup/check.py'], check=True, timeout=100)
    svc.gateway_ready(left.api.digest)
    svc.runtime_health(left.controller.digest)
    # Turning admission off never changes how accepted tasks are served.
    if not (changing_flag and (left.enabled > right.enabled or left.enrollment > right.enrollment)):
        verify_api(left, idle=True, require_empty=left.api == STUDENT_API and right.api != STUDENT_API)
    require(templates == both() and bindings() == baseline, 'concurrent change')
    svc.deploy(ns[app], app, old, new, check)
    print('PASS release', start, '->', target)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'stage', 'release', 'verify'))
    parser.add_argument('target', nargs='?', choices=list(STATES))
    args = parser.parse_args()
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    with (DIRECTORY / 'backend.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        run(args.action, args.target)
