"""Enroll an anchored 10 GiB experiment volume in the existing Longhorn backup group."""

import json
from pathlib import Path
import time

import home_daily as lh
from home_daily import check
from release_bundle import k as command


def k(*args):
    return command('-n', lh.NS, *args)


def get(kind, *names):
    return json.loads(k('get', kind, *names, '-o', 'json'))


JOB = 'lab-exchange-daily'
GROUP = 'lab-exchange'
LABEL = 'recurring-job-group.longhorn.io/' + GROUP
SPEC = dict(lh.SPEC, name=JOB, groups=[GROUP], cron='35 18 * * *', labels={'lab.example/purpose': JOB})
VOL = 'volumes.longhorn.io'
RJ = 'recurringjobs.longhorn.io'


def patch(v, field, value):
    k(
        'patch',
        VOL,
        v['metadata']['name'],
        '--type=json',
        '-p',
        json.dumps(
            [
                dict(op='test', path='/metadata/resourceVersion', value=v['metadata']['resourceVersion']),
                dict(op='replace', path='/spec/' + field, value=value),
            ]
        ),
    )


def members(root, volumes):
    """Older and current receipts use the same immutable binding, in different locations."""
    handles = set()
    for pattern in ('r50-*/volume.json', 'r79-operator/volumes/*/*/volume.json'):
        for file in root.glob(pattern):
            check(not file.is_symlink() and file.resolve().is_relative_to(root.resolve()), 'receipt path')
            row = json.loads(file.read_text())
            handle = row['volume_handle']
            if handle not in volumes:
                continue
            binding = row['binding']
            sid = binding['storage_id']
            if pattern.startswith('r79'):
                check(
                    sid == file.parent.parent.name and str(binding['generation']) == file.parent.name,
                    'wrong student receipt directory',
                )
            status = volumes[handle]['status']['kubernetesStatus']
            check(
                handle == 'pvc-' + row['pvc_uid']
                and row['namespace'] == 'coder-u-' + binding['coder_uuid']
                and row['claim'] == 'exchange-' + sid
                and (status['namespace'], status['pvcName'], status['pvName'])
                == (row['namespace'], row['claim'], handle),
                'student receipt mismatch',
            )
            handles.add(handle)
    return handles


def policy(anchor, apply=False, *, verified_detached=False, receipts=None):
    name = anchor['volume_handle']
    check(name == 'pvc-' + anchor['pvc_uid'], 'volume anchor')
    pv = get('pv', name)['spec']
    ref = pv['claimRef']
    check(
        (ref['uid'], ref['namespace'], ref['name'])
        == (anchor['pvc_uid'], anchor['namespace'], anchor['claim'])
        and pv['csi']['driver'] == 'driver.longhorn.io'
        and pv['csi']['volumeHandle'] == name
        and pv['storageClassName'] == 'lab-exchange-longhorn'
        and pv['persistentVolumeReclaimPolicy'] == 'Retain',
        'PV',
    )
    target = get('backuptargets.longhorn.io', 'nas-main')
    check(
        target['status']['available']
        and target['spec']['backupTargetURL'].split('?')[0] == 'nfs://192.168.1.201:/nas/longhorn-backup',
        'NAS',
    )
    vols = {v['metadata']['name']: v for v in get(VOL)['items']}
    root = receipts or Path(__file__).resolve().parents[2] / 'target'
    known = members(root, vols) | {name}
    check(
        all(n in known or v['metadata']['labels'].get(LABEL) != 'enabled' for n, v in vols.items()),
        'foreign member',
    )
    v = vols[name]
    status = v['status']['kubernetesStatus']
    check(
        status['namespace'] == ref['namespace']
        and status['pvcName'] == ref['name']
        and status['pvName'] == name
        and v['spec']['size'] == str(10 * 1024**3),
        'volume identity',
    )
    jobs = {j['metadata']['name']: j for j in get(RJ)['items']}
    check(
        all(n == JOB or GROUP not in (j['spec'].get('groups') or []) for n, j in jobs.items()),
        'group reused',
    )
    check(JOB in jobs, 'missing experiment backup schedule')
    job = jobs[JOB]
    check(
        all(job['spec'].get(a) == b for a, b in SPEC.items()) and not job['spec'].get('parameters'),
        'schedule drift',
    )
    cron = get('cronjob', JOB)['spec']
    check(cron['schedule'] == SPEC['cron'] and not cron.get('suspend'), 'cron inactive')
    if apply:
        detached = (
            verified_detached
            and v['status'].get('state') == 'detached'
            and v['status']['robustness'] == 'unknown'
            and v['spec']['numberOfReplicas'] == 2
            and get('settings.longhorn.io', 'allow-recurring-job-while-volume-detached')['value'] == 'true'
        )
        check(detached or v['status']['robustness'] == 'healthy', 'not healthy')
        if v['spec']['backupTargetName'] == 'default':
            check(not v['status'].get('lastBackup'), 'existing backup')
            patch(v, 'backupTargetName', 'nas-main')
            v = get(VOL, name)
        check(v['spec']['backupTargetName'] == 'nas-main', 'target')
    if apply and v['metadata']['labels'].get(LABEL) != 'enabled':
        v = get(VOL, name)
        k('label', VOL, name, LABEL + '=enabled', '--resource-version=' + v['metadata']['resourceVersion'])
        time.sleep(2)
        v = get(VOL, name)
    check(
        v['metadata']['labels'].get(LABEL) == 'enabled' and v['spec']['backupTargetName'] == 'nas-main',
        'unprotected',
    )
    return {name: v}
