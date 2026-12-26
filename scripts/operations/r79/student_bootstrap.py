"""Prepare a new experiment claim. Existing retained volumes never enter here."""

import json
import sys
import time

from student_control import Guard, LAB, OPS, ROOT, check, get, kube, pin, uid
from student_objects import delete_checked

sys.path[:0] = [str(OPS), str(ROOT / 'deploy/platform')]
from compute_fleet import COMPUTE, STORAGE
from exchange_images import BOOTSTRAP_IMAGE
from exchange_longhorn import bootstrap, contract, verify

LONGHORN = 'longhorn-system'


def pending(disk):
    return dict(binding=disk.binding, namespace=disk.ns, pending=dict(exchange=disk.exchange()))


def create(actor, manifest):
    data = json.dumps(manifest).encode()
    args = [*actor, 'create', '-f', '-', '-o', 'json']
    kube(*args, '--dry-run=server', data=data)
    return json.loads(kube(*args, data=data))


def claim(disk, *, closing=False):
    """Bind exactly the requested PVC. A close may complete a pending bind, never create one."""
    check(disk.phase() == 'pending', 'storage')
    wanted = contract.pending_pvc(pending(disk), True)
    existing = get('pvc', disk.claim, disk.ns, optional=True)
    if not existing:
        check(not (disk.directory / 'volume.json').exists(), 'storage')
        if closing:
            return None
        with disk.publisher(bootstrap=True) as actor:
            check(disk.phase() == 'pending', 'storage')
            existing = create(actor, wanted)
    meta = existing['metadata']
    check(
        not meta.get('deletionTimestamp')
        and meta['name'] == disk.claim
        and meta['namespace'] == disk.ns
        and all(meta['annotations'].get(k) == v for k, v in wanted['metadata']['annotations'].items())
        and meta['labels'][LAB + 'owner-id'] == disk.owner,
        'storage',
    )
    kube(
        'wait',
        '-n',
        disk.ns,
        'pvc/' + disk.claim,
        '--for=jsonpath={.status.phase}=Bound',
        '--timeout=100s',
        timeout=110,
    )
    volume, _ = disk.volume()
    check(volume == uid(meta['uid']), 'storage')
    return volume


def observation(disk, volume):
    pvc = get('pvc', disk.claim, disk.ns)
    handle = 'pvc-' + volume
    pv = get('pv', handle)['spec']
    storage = get('sc', contract.CLASS)
    return dict(
        observed=True,
        source='cluster',
        namespace=disk.ns,
        claim=disk.claim,
        pvc_uid=volume,
        generation=disk.generation,
        posix_uid=disk.posix,
        volume_handle=handle,
        pvc=dict(
            uid=pvc['metadata']['uid'],
            phase=pvc['status']['phase'],
            accessModes=pvc['spec']['accessModes'],
            capacity=pvc['status']['capacity']['storage'],
            storageClassName=pvc['spec']['storageClassName'],
        ),
        pv=dict(pv, reclaimPolicy=pv['persistentVolumeReclaimPolicy']),
        storageClass=dict(name=storage['metadata']['name'], parameters=storage['parameters']),
    )


def health(handle):
    """Collect actual replica and share-manager placement while the claim is mounted."""
    volume = get('volumes.longhorn.io', handle, LONGHORN)
    if volume['status']['robustness'] != 'healthy':
        return None
    manager = get('pod', 'share-manager-' + handle, LONGHORN, optional=True)
    if not manager or not any(
        c['type'] == 'Ready' and c['status'] == 'True' for c in manager['status'].get('conditions', [])
    ):
        return None
    replicas = [
        dict(node=r['spec']['nodeID'], healthy=r['status']['currentState'] == 'running')
        for r in get('replicas.longhorn.io', ns=LONGHORN)['items']
        if r['spec']['volumeName'] == handle
    ]
    if (
        volume['metadata']['name'] != handle
        or len(replicas) != volume['spec']['numberOfReplicas']
        or not all(r['healthy'] for r in replicas)
    ):
        return None
    return dict(
        volume=dict(name=handle, robustness='healthy', replicas=replicas),
        shareManager=dict(ready=True, node=manager['spec']['nodeName']),
    )


def verify_pod(pod, plan):
    """Reject a foreign name or replaced Pod before log access or removal."""
    wanted, meta = plan['metadata'], pod['metadata']
    expected, actual = plan['spec'], pod['spec']
    (container,) = actual['containers']
    check(
        (meta['name'], meta['namespace']) == (wanted['name'], wanted['namespace'])
        and not meta.get('ownerReferences')
        and all(meta['labels'].get(k) == v for k, v in wanted['labels'].items())
        and all(container.get(k) == v for k, v in expected['containers'][0].items())
        and all(actual.get(k) == v for k, v in expected.items() if k != 'containers')
        and not container.get('command')
        and not actual.get('initContainers')
        and not actual.get('ephemeralContainers')
        and not actual.get('hostNetwork'),
        'changed',
    )
    return uid(meta['uid'])


def observe(job, disk, volume, plan, data, actor):
    name = plan['metadata']['name']
    pod = get('pod', name, disk.ns, optional=True)
    if pod is None:
        pod = create(actor, plan)
    identity = verify_pod(pod, plan)
    try:
        for attempt in range(90):
            if attempt and attempt % 30 == 0:
                job.report('renew')
            if 'volume' not in data:
                data.update(health('pvc-' + volume) or {})
            current = get('pod', name, disk.ns)
            check(verify_pod(current, plan) == identity, 'changed')
            phase = current['status']['phase']
            if phase == 'Succeeded':
                check('volume' in data, 'storage', retry=True)
                data['bootstrap'] = json.loads(kube('logs', name, '-n', disk.ns, '-c', 'bootstrap'))
                return
            check(phase != 'Failed', 'storage')
            time.sleep(1)
        raise Guard('storage', retry=True)
    finally:
        remove_pod(disk, plan, actor, identity)


def remove_pod(disk, plan, actor, expected_uid=None):
    name = plan['metadata']['name']
    pod = get('pod', name, disk.ns, optional=True)
    if pod:
        identity = verify_pod(pod, plan)
        check(not expected_uid or expected_uid == identity, 'changed')
        delete_checked(pod['metadata'], 'api/v1', 'pods', actor)
        kube('wait', '-n', disk.ns, 'pod/' + name, '--for=delete', '--timeout=90s', timeout=100)


def prepare(job, disk, *, closing=False):
    disk.clear_publisher(bootstrap=True)
    disk.clear_publisher()
    volume = claim(disk, closing=closing)
    if not volume:
        return None
    pin(disk.directory / 'volume.json', disk.anchor(volume))
    receipt = disk.directory / 'verified.json'
    row = pending(disk)
    candidate = contract.candidate([row], True)
    data = observation(disk, volume)
    plan = bootstrap.first_attachment(row, candidate, data, BOOTSTRAP_IMAGE)
    check(plan['metadata']['name'] == 'exchange-bootstrap-' + disk.sid, 'storage')
    expected = disk.exchange(volume)
    targets = dict(compute_nodes=COMPUTE, storage_nodes=STORAGE)
    if not receipt.exists():
        job.report('renew')
        with disk.publisher(bootstrap=True) as actor:
            check(disk.phase() == 'pending' and disk.volume()[0] == volume, 'storage')
            observe(job, disk, volume, plan, data, actor)
        check(
            bootstrap.pod_plan(row, candidate, data, BOOTSTRAP_IMAGE, **targets)['pod'] == plan, 'storage'
        )
        result = verify.verify(candidate, dict(exchange=expected), data, **targets)
        check(result['publishable'] and disk.volume()[0] == volume and disk.phase() == 'pending', 'storage')
        pin(receipt, result)
    else:
        check(not get('pod', plan['metadata']['name'], disk.ns, optional=True), 'storage')
    body = dict(expected, namespace=disk.ns, coder_uuid=disk.owner)
    del body['phase']
    pin(
        receipt, dict(publishable=True, problems=[], ready=dict(exchange=expected), policy_observation=body)
    )
    check(
        all(not get('rolebinding', name, disk.ns, optional=True) for name in disk.publisher_names),
        'storage',
    )
    return volume
