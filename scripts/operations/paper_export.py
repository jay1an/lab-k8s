"""Check, rehearse or switch only the read-only ZIP worker on the 02 Cloud singleton.

The 01 receiver is a separate host installation. Both revisions use the same
receipt and data layout. Leave both immutable code maps in place for rollback.
"""
import argparse
from copy import deepcopy
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud_release as release
import paper_receiver as receiver
from control02.paper_export_probe import IMAGES, api, evict, get, image_ids, rehearse
from lab_health import edge, local, observe, papers
from lab_health.cluster import Cluster
from maintenance_lock import maintenance
from r59.cloud import app, current, require

MODES = ('check', 'prepare', 'install', 'rollback')


@dataclass
class Baseline:
    controller: dict
    pod: dict
    claims: dict
    pin: str


def identity(obj):
    return obj['metadata']['uid']


def binding(spec):
    volume, = [v for v in spec['volumes'] if v['name'] == papers.MOUNT['name']]
    container, = [c for c in spec['containers'] if c['name'] == 'app']
    return papers.projection(volume['configMap'], container['volumeMounts'])


def check_pair(controller, pod):
    spec, status = controller['spec'], controller['status']
    template = spec['template']['spec']
    owner, = [o for o in pod['metadata']['ownerReferences'] if o.get('controller')]
    require(controller['metadata']['labels'] == papers.OWNER and spec['replicas'] == 1
            and spec['updateStrategy']['type'] == 'OnDelete' and owner['uid'] == identity(controller)
            and status['observedGeneration'] == controller['metadata']['generation']
            and status['updateRevision'] == pod['metadata']['labels']['controller-revision-hash']
            and status['readyReplicas'] == status['updatedReplicas'] == 1, 'unexpected Cloud controller')
    require(template['nodeSelector'] == {'kubernetes.io/hostname': 'lab-control-02'}
            and {c['name']: c['image'] for c in template['containers']} == IMAGES
            and not template.get('initContainers') and template['automountServiceAccountToken'] is False,
            'unexpected Cloud placement or images')
    require(binding(template) == binding(pod['spec']), 'Cloud code reference changed')
    # Kubernetes adds its own eviction tolerations. Never roll unrelated pending changes.
    for field, value in template.items():
        if field == 'tolerations':
            require(all(item in pod['spec'][field] for item in value), 'Cloud tolerations changed')
        else:
            require(pod['spec'].get(field) == value, 'Cloud template differs from the running instance')


def claim_bindings(spec):
    claims = {v['persistentVolumeClaim']['claimName'] for v in spec['volumes'] if 'persistentVolumeClaim' in v}
    require({'lab-cloud-db-state-02', 'lab-cloud-app-state-02', 'lab-cloud-live-data-02',
             'lab-cloud-paper-v2-02'} <= claims, 'required volume absent')
    result = {c['metadata']['name']: (identity(c), c['spec']['volumeName'])
              for c in get('pvc')['items'] if c['metadata']['name'] in claims
              and c['status']['phase'] == 'Bound' and not c['metadata'].get('deletionTimestamp')}
    require(result.keys() == claims, 'missing or unbound Cloud volume')
    return result


def inspect():
    uid = current()
    controller, pod = get('sts/cloud'), get('pod/cloud-0')
    require(identity(pod) == uid, 'Cloud changed during inspection')
    check_pair(controller, pod)
    claims = claim_bindings(pod['spec'])
    pin = papers.deployed(Cluster())
    require(binding(pod['spec']) == papers.CONFIGS[pin] and papers.mounted_files(release.php) == pin,
            'unexpected mounted worker')
    release.verify_paper_runtime(release.CLOUD_TARGET)
    require(current() == uid, 'Cloud changed during inspection')
    print('PASS Cloud worker', pin[:12], 'and bound volumes', len(claims))
    return Baseline(controller, pod, claims, pin)


def replacement(controller, pin):
    desired = deepcopy(controller['spec'])
    spec = desired['template']['spec']
    previous = binding(spec)
    i, = [i for i, v in enumerate(spec['volumes']) if v['name'] == papers.MOUNT['name']]
    path = f'/spec/template/spec/volumes/{i}/configMap/name'
    name = papers.CONFIGS[pin]
    spec['volumes'][i]['configMap']['name'] = name
    changes = [
        dict(op='test', path='/metadata/uid', value=identity(controller)),
        dict(op='test', path='/metadata/resourceVersion', value=controller['metadata']['resourceVersion']),
        dict(op='test', path=path, value=previous),
        dict(op='replace', path=path, value=name),
    ]
    return desired, changes


def change(controller, pin, *, preview=False):
    desired, patch = replacement(controller, pin)
    flags = ['--dry-run=server'] if preview else []
    result = api('patch', 'sts/cloud', '--type=json', '-p', json.dumps(patch), '-o', 'json', *flags)
    require(identity(result) == identity(controller) and result['spec'] == desired,
            'unexpected change to the Cloud template')
    return result


def wait_for(predicate, seconds, detail):
    end = time.monotonic() + seconds
    while True:
        found = predicate()
        if found:
            return found
        require(time.monotonic() < end, detail)
        time.sleep(1)


def observed(controller):
    live = get('sts/cloud')
    require(identity(live) == identity(controller) and live['spec'] == controller['spec'],
            'Cloud template changed during switch')
    return live['status']['observedGeneration'] == controller['metadata']['generation']


def serving(pod):
    return (pod['status']['phase'] == 'Running'
            and any(c['type'] == 'Ready' and c['status'] == 'True'
                    for c in pod['status'].get('conditions', [])))


def ready(pin):
    pod = get('pod/cloud-0', optional=True)
    if not pod or pod['metadata'].get('deletionTimestamp') or not serving(pod):
        return False
    status = get('sts/cloud')['status']
    return (binding(pod['spec']) == papers.CONFIGS[pin] and status.get('updatedReplicas') == 1
            and status.get('readyReplicas') == 1
            and status['updateRevision'] == pod['metadata']['labels']['controller-revision-hash'])


def quiet_jobs():
    # Nextcloud cron runs every five minutes. For systemd jobs, inspect the
    # actual next trigger so changes to the backup schedule are respected.
    now = time.time()
    if not 25 < now % 300 < 260:
        return False
    jobs = ('lab-library-r45', 'research-archive-watch', 'research-archive-backup', 'research-archive-security')
    timers = json.loads(local.run('systemctl', 'list-timers', '--no-pager', '--all', '--output=json',
                                  *(job + '.timer' for job in jobs)))
    times = {row['activates']: row.get('next') for row in timers}
    if any(type(times.get(job + '.service')) is not int or times[job + '.service'] / 1e6 - now < 22
           for job in jobs):
        return False
    output = local.run('systemctl', 'show', *(job + '.service' for job in jobs), '-p', 'Id,ActiveState,Result')
    rows = [dict(line.split('=', 1) for line in row.splitlines()) for row in output.split('\n\n')]
    return {row['Id'] for row in rows if row['ActiveState'] == 'inactive' and row['Result'] == 'success'} == {
        job + '.service' for job in jobs
    }


def no_handoffs():
    return release.php(r"""
        $base = '/archive-store/nextcloud-data/lab_papers_v2';
        if (!is_readable($base.'/queue') || glob($base.'/queue/*/.pending-v*', GLOB_ERR) !== []) exit;
        if (is_dir($base.'/exports')) {
            $jobs = glob($base.'/exports/*.job.json', GLOB_ERR);
            if ($jobs === false) exit;
            foreach ($jobs as $job) {
                if (!is_file(substr($job, 0, -9).'.exit')) exit;
            }
        }
        echo 'CLEAR';
    """) == 'CLEAR'


def idle():
    return quiet_jobs() and release.quiet() and no_handoffs()


def verify_after(before, pin):
    wait_for(lambda: ready(pin), 230, 'Cloud did not become ready')
    after = inspect()
    require(identity(after.controller) == identity(before.controller) and after.pin == pin
            and after.controller['spec'] == replacement(before.controller, pin)[0]
            and after.claims == before.claims and image_ids(after.pod) == image_ids(before.pod),
            'Cloud identity, template, volumes or images changed')
    subprocess.run([*app, '/usr/bin/python3', '-IB', '/opt/lab-papers/paper_v2_runtime.py', 'trial'],
                   timeout=45, check=True)

    def gateway_ready():
        return all(row.status != 'fail' for row in observe('cloud', '网盘', edge.cloud, '等待网盘入口恢复'))

    wait_for(gateway_ready, 25, 'Cloud gateway not ready')
    print('PASS mounted ZIP trial, HTTPS, images and all persistent bindings preserved')


def undo(before, desired):
    # Read back after an ambiguous API response. Never overwrite an unrelated change.
    live = get('sts/cloud')
    require(identity(live) == identity(before.controller), 'Cloud controller replaced, inspect manually')
    if live['spec'] == desired:
        live = change(live, before.pin)
    require(live['spec'] == before.controller['spec'], 'unrelated Cloud change, inspect manually')
    wait_for(lambda: observed(live), 30, 'rollback template not observed')
    pod = get('pod/cloud-0', optional=True)
    if pod and not pod['metadata'].get('deletionTimestamp') and binding(pod['spec']) != papers.CONFIGS[before.pin]:
        require(pod['spec']['volumes'] == desired['template']['spec']['volumes']
                and any(r.get('controller') and r['uid'] == identity(live) for r in pod['metadata']['ownerReferences']),
                'unexpected replacement, inspect manually')
        if serving(pod):
            wait_for(idle, 300, 'Cloud is busy, do not interrupt it for rollback')
        evict('cloud-0', identity(pod))
    verify_after(before, before.pin)
    print('PASS previous Cloud code restored')


def switch(before, pin):
    require(pin != before.pin, 'same version')
    desired, _ = replacement(before.controller, pin)
    try:
        live = change(before.controller, pin)
        wait_for(lambda: observed(live), 30, 'new template not observed')
        require(identity(get('pod/cloud-0')) == identity(before.pod) and idle(), 'Cloud no longer idle')
        start = time.monotonic()
        evict('cloud-0', identity(before.pod))
        verify_after(before, pin)
        print('PASS Cloud replaced and verified in', round(time.monotonic()-start, 1), 'seconds')
    except BaseException:
        undo(before, desired)
        raise


def run(mode):
    require(mode in MODES, 'unknown paper export action')
    first = inspect()
    if mode == 'check':
        return
    target = receiver.OLD if mode == 'rollback' else receiver.NEW
    if first.pin == target and mode != 'prepare':
        print('Already installed, no restart')
        return
    rehearse(first.controller['spec']['template']['spec'], first.pod, target)
    change(first.controller, target, preview=True)
    print('PASS server validation of the single export code reference')
    if mode == 'prepare':
        return
    require(all(r.status == 'ok' for r in local.snapshots()), 'check backup freshness before switching')
    if target == receiver.NEW:
        installed = receiver.installed(receiver.HOME, 0)
        require(receiver.digest(installed[receiver.MODULE]) == target, 'update the 01 receiver first')
    release.drain()
    print('Waiting for a quiet interval between Cloud background jobs')
    wait_for(idle, 330, 'no quiet interval, active instance unchanged')
    with maintenance(release.LOCK, release.LOCK.with_name('backend.lock')):
        before = inspect()
        require(identity(before.pod) == identity(first.pod) and before.claims == first.claims
                and before.controller['spec'] == first.controller['spec'] and before.pin == first.pin,
                'Cloud changed since rehearsal')
        require(idle(), 'Cloud busy before switch, instance unchanged')
        switch(before, target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=MODES)
    args = parser.parse_args()
    os.umask(0o077)
    require(os.uname().nodename == 'lab-control-01', 'use control-01')
    run(args.action)
