#!/usr/bin/env python3
"""Correct only the not-yet-initialized admin PV's CSI handle, retaining both disks."""
import argparse
import json
from pathlib import Path

from admin_cli import connected, OWNER
from common import kubeops, private_write, trial_support
from switch_empty_admin import wait_for


def run(bundle):
    target = json.loads((bundle / 'target.json').read_text())
    admitted = json.loads((bundle / 'evidence/admitted-longhorn-volume.json').read_text())
    handle, pvname = admitted['metadata']['name'], target['volume']
    namespace, claim = 'coder-u-' + OWNER, target['claim']
    live_volume = kubeops.get('volumes.longhorn.io', handle, 'longhorn-system')
    if (live_volume['metadata']['uid'] != admitted['metadata']['uid']
            or live_volume['spec']['size'] != str(100 << 30)
            or live_volume['spec']['backupTargetName'] != 'nas-main'
            or live_volume['status']['state'] != 'detached'
            or live_volume['status'].get('actualSize') != 0):
        raise ValueError('backend is not the observed, unused admin volume')
    home = json.loads(trial_support.sql(
        f"SELECT row_to_json(h) FROM homes h WHERE coder_user_id='{OWNER}'"))
    if home['status'] != 'PROVISIONING' or home['initialized'] or home['volume_name'] != pvname:
        raise ValueError('refuse replacing an initialized or unexpected admin claim')
    pods = json.loads(kubeops.kube(['-n', namespace, 'get', 'pods', '-o', 'json']))['items']
    for pod in pods:
        labels = pod['metadata'].get('labels', {})
        if (pod['status']['phase'] != 'Pending' or labels.get('lab.example/home-init') != 'true'
                or labels.get('lab.example/home-task-id') != str(home['provision_task_id'])
                or any(s.get('state', {}).get('running') or s.get('state', {}).get('terminated')
                       for s in pod['status'].get('containerStatuses', []))):
            raise ValueError('a Pod has started or is not the current admin init task')
    pvc = kubeops.get('pvc', claim, namespace)
    observed = json.loads((bundle / 'evidence/new-pvc-bound.json').read_text())
    if pvc['metadata']['uid'] != observed['metadata']['uid']:
        raise ValueError('unexpected canonical PVC instance')
    pv = json.loads(kubeops.kube(['get', 'pv', pvname, '-o', 'json']))
    if pv['spec']['csi']['volumeHandle'] != pvname or pv['spec']['persistentVolumeReclaimPolicy'] != 'Retain':
        raise ValueError('unexpected PV to correct')
    runtime = kubeops.get('deployment', 'lab-runtime', 'lab-runtime-system')
    quota = kubeops.get('resourcequota', 'lab-runtime-budget', namespace)
    initial = trial_support.ops.quantity_bytes(quota['status']['used']['requests.storage'])
    if runtime['spec']['replicas'] != 1 or initial != 100 << 30:
        raise ValueError('unexpected Runtime/quota state')
    with connected(bundle) as cli:
        state = cli('status')
        if state['state'] != 'SWITCHED' or state['target'] != target:
            raise ValueError('the existing migration target changed')
        paused = False
        try:
            kubeops.kube(['-n', 'lab-runtime-system', 'scale', 'deployment/lab-runtime', '--current-replicas=1', '--replicas=0'])
            paused = True
            selector = ','.join(f'{k}={v}' for k, v in runtime['spec']['selector']['matchLabels'].items())
            wait_for(lambda: not json.loads(kubeops.kube(['-n', 'lab-runtime-system', 'get', 'pods', '-l', selector, '-o', 'json']))['items'])
            private_write(bundle / 'evidence/handle-repair-before.json', {'pvc': pvc, 'pv': pv, 'backend': live_volume})
            for pod in pods:
                kubeops.kube(['-n', namespace, 'delete', 'pod', pod['metadata']['name'], '--wait=true', '--timeout=45s'], timeout=50)
            wait_for(lambda: not any(x['spec']['source'].get('persistentVolumeName') == pvname for x in
                json.loads(kubeops.kube(['get', 'volumeattachments.storage.k8s.io', '-o', 'json']))['items']))
            kubeops.kube(['-n', namespace, 'delete', 'pvc', claim, '--wait=true', '--timeout=45s'], timeout=50)
            wait_for(lambda: trial_support.ops.quantity_bytes(kubeops.get('resourcequota', 'lab-runtime-budget', namespace)
                     ['status']['used']['requests.storage']) == 0)
            kubeops.kube(['delete', 'pv', pvname, '--wait=true', '--timeout=45s'], timeout=50)
            # Keep the actual Longhorn Volume untouched; only recreate its Retain binding with the admitted handle.
            kubeops.kube(['create', '-f', str(bundle / 'objects/canonical-pv.yaml')])
            kubeops.kube(['create', '-f', str(bundle / 'objects/canonical-pvc.yaml')])
            wait_for(lambda: kubeops.get('pvc', claim, namespace)['status'].get('phase') == 'Bound')
            current = kubeops.get('pvc', claim, namespace)
            current_pv = json.loads(kubeops.kube(['get', 'pv', pvname, '-o', 'json']))
            if (current_pv['spec']['csi']['volumeHandle'] != handle
                    or current_pv['spec']['claimRef']['uid'] != current['metadata']['uid']):
                raise ValueError('corrected binding does not match its actual backend')
            private_write(bundle / 'evidence/handle-repair-bound.json', {'pvc': current, 'pv': current_pv,
                          'backend_name': handle, 'backend_unchanged': True, 'policy_target_unchanged': True})
        finally:
            if paused:
                kubeops.kube(['-n', 'lab-runtime-system', 'scale', 'deployment/lab-runtime', '--current-replicas=0', '--replicas=1'])
    return {'corrected': True, 'PV_name': pvname, 'CSI_handle': handle,
            'old_NFS_retained': True, 'actual_Longhorn_volume_retained': True, 'quota_increased': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--execute', action='store_true', required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.bundle.resolve(strict=True))))
