"""Set only the writable-primary readiness check, with an isolated restore before roll-out."""

import copy
from datetime import datetime
import json
import runpy
import time

from maintenance_lock import maintenance
from . import exercise, kube, postgres
from .kube import DB_NS, GuardError, require
from .readiness import PROBE

DB = 'postgres'
POD = 'postgres-0'
SELECTOR = {'app.kubernetes.io/name': DB}
CLAIMS = {'data': 'candidate-pg-data-02', 'backups': 'candidate-pg-backups-02'}
PROBE_PATH = '/spec/template/spec/containers/0/readinessProbe'
LOCK = kube.ROOT / 'target/r71/backend.lock'


def container(template):
    spec = template['spec']
    require(spec['nodeSelector'] == {'kubernetes.io/hostname': kube.NODE}
            and len(spec['containers']) == 1 and not spec.get('initContainers'), 'database placement changed')
    pg = spec['containers'][0]
    require(pg['name'] == DB and pg['image'] == postgres.IMAGE and not pg.get('command')
            and pg['args'] == ['postgres', '-c', 'max_connections=200', '-c', 'shared_buffers=256MB'],
            'unrecognised PostgreSQL runtime')
    require(not pg.get('livenessProbe') and not pg.get('startupProbe')
            and ('readinessProbe' not in pg or pg['readinessProbe'] == PROBE), 'different probe already present')
    claims = {v['name']: v['persistentVolumeClaim']['claimName'] for v in spec['volumes']
              if 'persistentVolumeClaim' in v}
    require(claims == CLAIMS, 'database claims changed')
    env = {v['name']: v for v in pg.get('env', [])}
    for key in ('POSTGRES_USER', 'POSTGRES_PASSWORD'):
        ref = env[key]['valueFrom']['secretKeyRef']
        require(ref['name'] == 'postgres-auth' and ref['key'] == key and not ref.get('optional'),
                'unexpected database credentials reference')
    return pg


def inspect():
    state = kube.get(DB_NS, 'statefulset', DB)
    spec = state['spec']
    require(not state['metadata'].get('deletionTimestamp') and spec['replicas'] == 1
            and spec['serviceName'] == DB and spec['selector'] == {'matchLabels': SELECTOR}
            and spec['updateStrategy'] == {'type': 'RollingUpdate', 'rollingUpdate': {'partition': 0}},
            'unexpected update strategy or service')
    container(spec['template'])
    svc = kube.get(DB_NS, 'service', DB)['spec']
    require(svc['type'] == 'ClusterIP' and svc['selector'] == SELECTOR and svc['clusterIP'] != 'None'
            and not svc.get('publishNotReadyAddresses') and len(svc['ports']) == 1
            and svc['ports'][0]['port'] == svc['ports'][0]['targetPort'] == 5432, 'service does not gate traffic')
    for name in CLAIMS.values():
        claim = kube.get(DB_NS, 'pvc', name)
        require(not claim['metadata'].get('deletionTimestamp') and claim['status']['phase'] == 'Bound'
                and claim['spec']['volumeName'] == name, 'database claim not bound')
    return state


def stable(state):
    status = state['status']
    return (status.get('observedGeneration') == state['metadata']['generation']
            and status.get('currentRevision') == status.get('updateRevision')
            and all(status.get(f) == 1 for f in ('replicas', 'readyReplicas', 'updatedReplicas', 'availableReplicas')))


def runner(state, *, ready=True):
    pod = kube.get(DB_NS, 'pod', POD)
    require(pod['spec']['nodeName'] == kube.NODE and
            any(ref['uid'] == state['metadata']['uid'] and ref.get('controller')
                for ref in pod['metadata']['ownerReferences']), 'database Pod changed owner')
    if ready:
        require(serving(state, pod), 'database endpoint not ready')
    return pod


def serving(state, pod):
    return (stable(state) and not pod['metadata'].get('deletionTimestamp')
                and pod['metadata']['labels']['controller-revision-hash'] == state['status']['currentRevision']
                and pod['spec']['containers'][0].get('readinessProbe') == container(state['spec']['template']).get('readinessProbe')
                and kube.ready_endpoint(DB_NS, DB, pod['metadata']['uid']) is True)


def read(db, sql):
    require(db in {'postgres', *postgres.DATABASES}, 'unknown platform database')
    return kube.execute(DB_NS, POD, DB, 'psql', '-XqAtw', '-v', 'ON_ERROR_STOP=1',
                        '-U', 'candidate_bootstrap_admin', '-d', db,
                        data=("BEGIN READ ONLY; SET LOCAL statement_timeout='3s'; " + sql +
                              '; ROLLBACK;').encode(), timeout=8).strip()


def verify_sql():
    # The running pod must support this check even before the template is patched.
    kube.execute(DB_NS, POD, DB, *PROBE['exec']['command'], timeout=8)
    system = read('postgres', 'SELECT system_identifier FROM pg_control_system()')
    require(system == b'7709006589458862107', 'unexpected platform database identity')
    for db, tables in postgres.DATABASES.items():
        require(read(db, f'SELECT EXISTS(SELECT FROM {tables[0]})') == b't', 'application database unavailable')
    print('PASS primary identity, TCP authentication, SQL and three databases', flush=True)


def quiet():
    return (read('coder_candidate_r8', 'SELECT count(*) FROM provisioner_jobs WHERE completed_at IS NULL '
                 'AND canceled_at IS NULL') == b'0'
            and read('postgres', "SELECT count(*) FROM pg_stat_activity WHERE backend_type='client backend' "
                     "AND pid <> pg_backend_pid() AND xact_start < now()-interval '2 seconds'") == b'0')


def plan(state, enable):
    pg = container(state['spec']['template'])
    if ('readinessProbe' in pg) == enable:
        return []
    tests = [{'op': 'test', 'path': '/metadata/' + key, 'value': state['metadata'][key]}
             for key in ('uid', 'resourceVersion')]
    if enable:
        return tests + [{'op': 'add', 'path': PROBE_PATH, 'value': PROBE}]
    return tests + [{'op': 'test', 'path': PROBE_PATH, 'value': PROBE}, {'op': 'remove', 'path': PROBE_PATH}]


def patch(state, enable, *, dry=False):
    ops = plan(state, enable)
    require(ops, 'no transition requested')
    expected = copy.deepcopy(state['spec'])
    pg = expected['template']['spec']['containers'][0]
    if enable:
        pg['readinessProbe'] = PROBE
    else:
        del pg['readinessProbe']
    result = json.loads(kube.run('patch', 'statefulset', DB, '-n', DB_NS, '--type=json',
                                 '--patch-file=/dev/stdin', '-o', 'json', '--dry-run=' + ('server' if dry else 'none'),
                                 data=ops))
    require(expected == result['spec'] and result['metadata']['uid'] == state['metadata']['uid'],
            'update changed fields outside readiness')
    return result


def wait_changed(state, old_uid=None, seconds=110):
    def complete():
        live = kube.get(DB_NS, 'statefulset', DB)
        require(live['metadata']['uid'] == state['metadata']['uid'] and live['spec'] == state['spec'],
                'concurrent database change')
        if not stable(live):
            return False
        pod = runner(live, ready=False)
        # A ready StatefulSet and an updated EndpointSlice are independent observations.
        return pod['metadata']['uid'] != old_uid and serving(live, pod)

    kube.wait_for(complete, 'database did not recover', seconds, 2)
    verify_sql()


def retire_stuck_pod(before, rejected):
    """Only a still-unready Pod from the rejected rollout can block a reverted StatefulSet."""
    current = inspect()
    require(current['spec'] == before['spec'] and current['metadata']['uid'] == before['metadata']['uid'],
            'database changed during rollback')
    if not rejected or rejected == before['status']['currentRevision'] or stable(current):
        return
    status = current['status']
    if (status.get('observedGeneration') != current['metadata']['generation']
            or status.get('updateRevision') != before['status']['currentRevision']
            or status.get('replicas') != 1):
        return
    pod = runner(current, ready=False)
    meta = pod['metadata']
    if (not meta.get('deletionTimestamp') and meta['labels']['controller-revision-hash'] == rejected
            and pod['spec']['containers'][0].get('readinessProbe') == PROBE
            and pod['status'].get('phase') == 'Running'
            and any(c.get('type') == 'Ready' and c['status'] == 'False' for c in pod['status']['conditions'])
            and kube.ready_endpoint(DB_NS, DB, meta['uid']) is False):
        kube.run('delete', '--raw=/api/v1/namespaces/' + DB_NS + '/pods/' + POD, '-f', '-', data={
            'apiVersion': 'v1', 'kind': 'DeleteOptions',
            'preconditions': {key: meta[key] for key in ('uid', 'resourceVersion')}})


def undo_failed_check(before):
    """A failed readiness check can hold a StatefulSet rollout after reverting its template."""
    live = inspect()
    require(before['metadata']['uid'] == live['metadata']['uid'], 'database replaced, rollback stopped')
    if live['spec'] != before['spec']:
        expected = copy.deepcopy(before['spec'])
        expected['template']['spec']['containers'][0]['readinessProbe'] = PROBE
        require(live['spec'] == expected and live['metadata']['generation'] == before['metadata']['generation'] + 1,
                'concurrent database change, rollback stopped')
        reverted = patch(live, False)
        require(reverted['spec'] == before['spec'], 'rollback template mismatch')
        time.sleep(6)
        retire_stuck_pod(before, live['status'].get('updateRevision'))
    wait_changed(before, seconds=120)
    print('PASS previous database template restored', flush=True)


def maintenance_window(enable, *, apply):
    state = inspect()
    change = plan(state, enable)
    if not change:
        runner(state)
        verify_sql()
        print('Already in requested state, no restart.')
        return
    if enable:
        runner(state)
        verify_sql()
    patch(state, enable, dry=True)
    print('PASS server preview, only readiness changes', flush=True)
    if not apply:
        return
    if enable:
        runpy.run_path(str(kube.OPS / 'platform-backup/check.py'))['check']()
        home = postgres.BACKUP['PG_HOME']
        stamp = datetime.strptime((home/'last-backup').read_text().split('.')[0], postgres.BACKUP['STAMP'])
        if (datetime.now(postgres.BACKUP['TZ']).replace(tzinfo=None) - stamp).total_seconds() > 600:
            postgres.BACKUP['cycle']('pg', 'backup')
        exercise.check_probe()
    with maintenance(LOCK, postgres.BACKUP['PG_HOME'] / 'lock'):
        current = inspect()
        require(current['metadata']['uid'] == state['metadata']['uid'] and current['spec'] == state['spec'],
                'database has changed since preview')
        pod = runner(current, ready=enable)
        if enable:
            verify_sql()
            kube.wait_for(quiet, 'active builds or long transactions, maintenance deferred', 60, 3)
        print('Recreating only postgres-0, preserving its existing volumes', flush=True)
        try:
            changed = patch(current, enable)
            wait_changed(changed, pod['metadata']['uid'])
        except BaseException:
            if enable:
                undo_failed_check(current)
            raise
        print('PASS verified PostgreSQL rollout and new endpoint', flush=True)
