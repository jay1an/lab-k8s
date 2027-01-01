"""Read-only cluster prerequisites and the protected storage/quota snapshot."""

import json

from r71 import readiness, rollout_tools
from r71.service_state import NAMESPACES as ns
from r71.service_state import policy, runtime, setting
from r71.versions import CATALOG, TEMPLATES
from release_bundle import current, k, require


def read(*args):
    return json.loads(k('get', *args, '-o', 'json'))


def preflight():
    require(k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'cluster context')
    priority = read('priorityclass', 'lab-batch')
    require(priority['value'] == -10 and priority['preemptionPolicy'] == 'Never', 'batch priority changed')
    nodes = read('nodes')['items']
    ready = {
        n['metadata']['name']
        for n in nodes
        if any(c['type'] == 'Ready' and c['status'] == 'True' for c in n['status']['conditions'])
    }
    require(({'lab-control-01', 'lab-control-02'} | readiness.COMPUTE) <= ready, 'node unavailable')
    # 02 is intentionally reserved for pinned platform services. It rejects
    # unpinned workloads even while healthy. Never uncordon it to deploy.
    blocked = {n['metadata']['name'] for n in nodes if n['spec'].get('unschedulable')}
    require(not blocked.intersection({'lab-control-01'} | readiness.COMPUTE), 'node cordoned')
    if 'lab-control-02' in blocked:
        template = current(ns[policy], policy)['spec']
        tolerations = {x['key'] for x in template['tolerations'] if x.get('effect') == 'NoSchedule'}
        require(
            template['nodeSelector'].get('kubernetes.io/hostname') == 'lab-control-02'
            and {'lab.example/reserved', 'node.kubernetes.io/unschedulable'} <= tolerations,
            'reserved node policy',
        )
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
    require(
        any(v['name'] == CATALOG and v.get('configMap', {}).get('name') == CATALOG for v in spec['volumes'])
        and any(
            m['mountPath'] == '/etc/lab-images' and m['name'] == CATALOG and m.get('readOnly')
            for m in spec['containers'][0]['volumeMounts']
        ),
        'new workspace catalog not mounted',
    )
    if check_accounts:
        svc = rollout_tools.services()
        with svc.tpl.w.login(svc.tpl.w.a) as session:
            verify_templates(session)
        svc.pin.verify(TEMPLATES)


def verify_templates(session):
    svc = rollout_tools.services()
    for name, version in TEMPLATES.items():
        template = svc.tpl.w.api(session, '/api/v2/templates/' + svc.tpl.r.old[name]['template_id'])
        require(
            template['name'] == name and template['active_version_id'] == version,
            'template activation required before enrollment',
        )


def bindings():
    members = rollout_tools.services().members
    snapshot = {}
    for owner in members:
        namespace = 'coder-u-' + owner
        claims = read('pvc', '-n', namespace)['items']
        snapshot[owner] = {'hard': read('quota', 'lab-runtime-budget', '-n', namespace)['spec']['hard']}
        for kind in ('home', 'exchange'):
            (claim,) = [
                p for p in claims if p['spec'].get('storageClassName') == 'lab-' + kind + '-longhorn'
            ]
            meta, spec = claim['metadata'], claim['spec']
            require(
                meta['labels']['lab.example/owner-id'] == owner
                and not meta.get('deletionTimestamp')
                and spec['accessModes'] == ['ReadWriteMany']
                and spec['volumeName'] == 'pvc-' + meta['uid']
                and claim['status']['phase'] == 'Bound',
                'claim drift',
            )
            snapshot[owner][kind] = (meta['uid'], spec['resources'], claim['status']['capacity'])
    print('PASS verified claims and quotas for', len(members), 'owners')
    return snapshot


def verify_daily(template):
    members = rollout_tools.services().members
    for key in ('LAB_HOME_BACKUP_OBSERVE_ENABLED', 'LAB_HOME_BACKUP_OBSERVE_DAILY'):
        require(setting(template, key) == '1', 'shared backup reporting is off')
    scope = setting(template, 'LAB_HOME_BACKUP_OBSERVE_OWNERS')
    require(scope and set(members).issubset(scope.split(',')), 'existing daily reporting scope changed')
    job = read('recurringjobs.longhorn.io', 'coder-home-daily', '-n', 'longhorn-system')
    cron = read('cronjob', 'coder-home-daily', '-n', 'longhorn-system')
    check = readiness.home_daily(job, cron)
    require(check.ok, check.problem)
    print('PASS existing daily Home group and observer settings')
