#!/usr/bin/env python3
"""Controlled, empty-source-only canonical PVC replacement; old data retained."""
import argparse
import datetime
import json
from pathlib import Path
import time
import re

from admin_cli import connected, OWNER
from common import kubeops, private_write, trial_support


def wait_for(callback, seconds=60):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        result = callback()
        if result:
            return result
        time.sleep(1)
    raise TimeoutError('phase timed out; retain both volumes and the migration gate')


def run(bundle, execute=False):
    armed = json.loads((bundle / 'ARMED.json').read_text())
    receipt = json.loads((bundle / 'checks/source-empty.json').read_text())
    target = json.loads((bundle / 'target.json').read_text())
    for key in ('owner', 'source', 'nonce', 'migration_created_at'):
        if receipt[key] != armed[key]:
            raise ValueError('the source check is not for this migration window')
    checked = datetime.datetime.fromisoformat(receipt['checked_at'])
    created = datetime.datetime.fromisoformat(armed['migration_created_at'].replace('Z', '+00:00'))
    now = datetime.datetime.now(datetime.timezone.utc)
    if not created <= checked <= now or (now - checked).total_seconds() > 3600:
        raise ValueError('the empty source check is not fresh')
    meta = receipt['source_metadata']
    if (not meta['empty'] or (meta['uid'], meta['gid'], meta['mode']) != (10000, 10000, '0700')
            or armed['owner'] != OWNER or target != armed['target'] or target['desired_bytes'] != 100 << 30):
        raise ValueError('unexpected admin identity/capacity/source state')
    namespace, claim = 'coder-u-' + OWNER, target['claim']
    volume_input = (bundle / 'objects/longhorn-volume.yaml').read_text()
    backend = re.search(r'^  name: (\S+)$', volume_input, re.MULTILINE).group(1)
    pv_input = (bundle / 'objects/canonical-pv.yaml').read_text()
    handle = re.search(r'^    volumeHandle: (\S+)$', pv_input, re.MULTILINE).group(1)
    if len(backend) > 40 or backend != handle:
        raise ValueError('Longhorn backend must be <=40 characters and match the CSI handle')
    old = json.loads((bundle / 'evidence/old-pvc.json').read_text())
    pvc = kubeops.get('pvc', claim, namespace)
    if (pvc['metadata']['uid'], pvc['spec']) != (old['metadata']['uid'], old['spec']):
        raise ValueError('the original canonical claim changed')
    old_pv = json.loads(kubeops.kube(['get', 'pv', armed['old_pv'], '-o', 'json']))
    if (old_pv['spec']['persistentVolumeReclaimPolicy'] != 'Retain'
            or old_pv['spec']['claimRef']['uid'] != pvc['metadata']['uid']):
        raise ValueError('the retained old PV binding changed')
    pods = json.loads(kubeops.kube(['-n', namespace, 'get', 'pods', '-o', 'json']))['items']
    if any(v.get('persistentVolumeClaim', {}).get('claimName') == claim
           for pod in pods for v in pod['spec'].get('volumes', [])):
        raise ValueError('the old claim has a Pod consumer')
    runtime = kubeops.get('deployment', 'lab-runtime', 'lab-runtime-system')
    saved_runtime = json.loads((bundle / 'evidence/runtime-before.json').read_text())
    if (runtime['metadata']['uid'] != saved_runtime['metadata']['uid'] or runtime['spec']['replicas'] != 1
            or runtime['spec']['template'] != saved_runtime['spec']['template']):
        raise ValueError('the Runtime deployment changed')
    quota = kubeops.get('resourcequota', 'lab-runtime-budget', namespace)
    initial_used = trial_support.ops.quantity_bytes(quota['status']['used']['requests.storage'])
    if initial_used is None or initial_used < target['desired_bytes']:
        raise ValueError('quota usage is inconsistent with the old claim')
    backup = kubeops.get('backuptargets.longhorn.io', 'nas-main', 'longhorn-system')
    if not backup.get('status', {}).get('available'):
        raise ValueError('the real NAS backup target is unavailable')
    with connected(bundle) as cli:
        state = cli('status')
        if (state['state'] != 'COPYING' or state['migration']['created_at'] != armed['migration_created_at']
                or state['target'] != target):
            raise ValueError('the actual migration gate no longer matches the source check')
        plan = cli('plan')
        if not plan['is_admin'] or plan['active_reservations'] or plan['open_storage_task']:
            raise ValueError('admin role/reservation/task preconditions changed')
        if not execute:
            return {'checked': True, 'executed': False, 'capacity_gib': 100,
                    'source_empty': True, 'old_PV_retained': True}
        paused = False
        try:
            kubeops.kube(['-n', 'lab-runtime-system', 'scale', 'deployment/lab-runtime',
                          '--current-replicas=1', '--replicas=0'])
            paused = True
            selector = ','.join(f'{k}={v}' for k, v in runtime['spec']['selector']['matchLabels'].items())
            wait_for(lambda: not json.loads(kubeops.kube(['-n', 'lab-runtime-system', 'get', 'pods',
                     '-l', selector, '-o', 'json']))['items'])
            private_write(bundle / 'evidence/runtime-paused.json', {'paused': True, 'previous_replicas': 1})
            admitted = json.loads(kubeops.kube(['create', '-f', str(bundle / 'objects/longhorn-volume.yaml'), '-o', 'json']))
            if admitted['metadata']['name'] != backend:
                raise ValueError('Longhorn admission renamed the backend; stop before removing the old claim')
            kubeops.kube(['create', '-f', str(bundle / 'objects/canonical-pv.yaml')])
            private_write(bundle / 'evidence/new-volume-created.json', {'PV_name': target['volume'], 'volume_handle': backend, 'capacity_gib': 100})
            # Delete only the observed old PVC instance. Never remove its Retain PV or directory.
            checked_pvc = kubeops.get('pvc', claim, namespace)
            if checked_pvc['metadata']['uid'] != armed['old_claim_uid']:
                raise ValueError('canonical claim instance changed during maintenance')
            kubeops.kube(['-n', namespace, 'delete', 'pvc', claim, '--wait=true', '--timeout=45s'], timeout=50)

            def quota_released():
                current = kubeops.get('resourcequota', 'lab-runtime-budget', namespace)
                used = trial_support.ops.quantity_bytes(current['status']['used']['requests.storage'])
                return used is not None and used <= initial_used - target['desired_bytes']

            wait_for(quota_released)
            kubeops.kube(['create', '-f', str(bundle / 'objects/canonical-pvc.yaml')])

            def bound():
                current = kubeops.get('pvc', claim, namespace)
                if current['status'].get('phase') != 'Bound':
                    return None
                if (current['spec']['volumeName'] != target['volume']
                        or current['spec']['storageClassName'] != 'lab-home-longhorn'
                        or current['spec']['accessModes'] != ['ReadWriteMany']):
                    raise ValueError('new canonical claim bound to an unexpected volume')
                return current

            current = wait_for(bound)
            pv = json.loads(kubeops.kube(['get', 'pv', target['volume'], '-o', 'json']))
            if (pv['spec']['claimRef']['uid'] != current['metadata']['uid']
                    or pv['spec']['csi']['volumeHandle'] != backend
                    or pv['spec']['csi']['driver'] != 'driver.longhorn.io'):
                raise ValueError('new PV evidence differs from the approved target')
            private_write(bundle / 'evidence/new-pvc-bound.json', current)
            private_write(bundle / 'evidence/new-pv-bound.json', pv)
            home = cli('switch', '--target', str(bundle / 'target.json'),
                       '--reason', 'fresh source empty; retained old PV; exact canonical Longhorn binding verified')
            private_write(bundle / 'evidence/switch.json', home)
            return {'switched': True, 'runtime_ready': 'pending normal Runtime initialization/report',
                    'old_PV_retained': True, 'source_deleted': False, 'quota_increased': False}
        finally:
            if paused:
                current = kubeops.get('deployment', 'lab-runtime', 'lab-runtime-system')
                if (current['metadata']['uid'] != runtime['metadata']['uid']
                        or current['spec']['template'] != runtime['spec']['template']):
                    raise ValueError('Runtime changed externally; refusing to overwrite its new configuration')
                kubeops.kube(['-n', 'lab-runtime-system', 'scale', 'deployment/lab-runtime',
                              '--current-replicas=0', '--replicas=1'])
                private_write(bundle / 'evidence/runtime-resumed.json', {'resumed': True, 'replicas': 1})


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', type=Path, required=True)
    p.add_argument('--execute', action='store_true')
    args = p.parse_args()
    print(json.dumps(run(args.bundle.resolve(strict=True), args.execute)))
