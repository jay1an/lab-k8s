"""Converge a student experiment disk, optional Home views and the corresponding Cloud grants."""

import json
import time

from student_control import LAB, OPS, STATE, Guard, check, get, kube
from student_identity import idle
from student_bootstrap import health
from student_cloud import CLOUD, idle as connections_idle
from experiment_dav import Backend, LAYOUT, checked_controller
import experiment_dav
import experiment_cloud as cloud
import dav_artifact
import experiment_backup
from compute_fleet import COMPUTE, STORAGE
from exchange_images import DAV_IMAGE


def ready(disk):
    pods = disk.dav_pods(get)
    check(len(pods) == 1, 'mount', retry=True)
    (pod,) = pods
    meta, spec = pod['metadata'], pod['spec']
    (app,) = spec['containers']
    check(
        meta['namespace'] == disk.ns
        and meta['labels'][LAB + 'storage-id'] == disk.sid
        and meta['labels'][LAB + 'exchange-generation'] == str(disk.generation)
        and not meta.get('deletionTimestamp')
        and app['image'] == DAV_IMAGE
        and app['name'] == 'dav'
        and app['resources']['limits']['cpu'] == '1'
        and spec['volumes'][0]['persistentVolumeClaim']['claimName'] == disk.claim,
        'changed',
    )
    check(
        any(c['type'] == 'Ready' and c['status'] == 'True' for c in pod['status']['conditions']),
        'mount',
        retry=True,
    )
    return pod


def quiet(backend):
    disk = backend.disk
    pod = ready(disk)
    service = disk.find(backend.manifest('service'))
    check(service, 'mount')
    addresses = [service['spec']['clusterIP'], pod['status']['podIP']]

    def check_again():
        check(ready(disk)['metadata']['uid'] == pod['metadata']['uid'], 'changed')
        connections_idle(addresses, kube)

    for _ in range(10):
        connections_idle(addresses, kube)
        time.sleep(2)
    check_again()
    return check_again


def patch_home(backend, original, desired, idle_check):
    """Only replace the exact pod template that was just verified."""
    disk = backend.disk
    changes = [
        dict(op='test', path='/metadata/uid', value=original['metadata']['uid']),
        dict(op='test', path='/spec', value=original['spec']),
        dict(op='replace', path='/spec/template/spec', value=desired['spec']['template']['spec']),
    ]
    with disk.publisher() as actor:
        for mode in ('server', 'none'):
            if mode == 'none':
                backend.storage()
                idle_check()
            raw = kube(
                *actor,
                'patch',
                'deployment',
                disk.name,
                '--type=json',
                '--patch-file=/dev/stdin',
                '--dry-run=' + mode,
                '-o',
                'json',
                data=json.dumps(changes).encode(),
            )
            check(
                json.loads(raw)['spec']['template']['spec'] == desired['spec']['template']['spec'],
                'changed',
            )


def probe(backend):
    disk = backend.disk
    kube('-n', disk.ns, 'rollout', 'status', 'deployment/' + disk.name, '--timeout=115s', timeout=125)
    ready(disk)
    status = health('pvc-' + backend.volume)
    check(status, 'storage', retry=True)
    replicas = status['volume']['replicas']
    nodes = {r['node'] for r in replicas}
    check(
        1 <= len(replicas) == len(nodes) <= 2
        and nodes <= STORAGE
        and status['shareManager']['node'] in COMPUTE,
        'storage',
    )
    code = (OPS / 'dav_probe_access.php').read_text().removeprefix('<?php')
    results = json.loads(kube(*CLOUD, code, data=json.dumps(backend.probe_data()).encode()))
    check(
        len(results) == 4
        and results[:3] == [[0, 207], [0, 401], [0, 401]]
        and results[3] in ([0, 401], [0, 403], [0, 404]),
        'mount',
    )
    check(not get('rolebinding', disk.publisher_names[0], disk.ns, optional=True), 'permission')
    backend.storage()


def publish(job, disk, record):
    checked_controller()
    backend = Backend(disk, record['pvc_uid'])
    backend.prepare(create=True)
    disk.clear_publisher()
    job.report('renew')
    current, attached = backend.workload(job)
    projects = job.settings['projects']
    binding = experiment_dav.home(job) if projects else None
    desired = backend.deployment(binding)
    if projects:
        dav_artifact.packaged(disk.ns, LAYOUT, 'r79-dav').install(dry=False)
    for part in backend.parts():
        disk.ensure(part)
    if not current:
        backend.storage()
        with disk.publisher() as actor:
            disk.ensure(desired, actor)
    elif attached != projects:
        if not projects and cloud.has_mount(disk):
            cloud.set_views(backend, False)
        job.report('renew')
        idle_check = quiet(backend)
        if projects:
            check(experiment_dav.home(job) == binding, 'storage')
        patch_home(backend, current, desired, idle_check)
    check(disk.find(desired), 'changed')
    probe(backend)
    job.report('renew')
    experiment_backup.policy(disk.anchor(record['pvc_uid']), True, receipts=STATE.parent)
    cloud.enable(backend, projects)
    backend.storage()


def confirm_unpublished(backend):
    # Coder-only students can legitimately have no DAV state. A missing
    # receipt alone never proves that a Cloud endpoint has been withdrawn.
    disk = backend.disk
    backend.storage()
    names = [
        ('deployment', disk.name, disk.ns),
        ('service', disk.name, disk.ns),
        ('secret', 'exchange-dav-auth-' + disk.sid, disk.ns),
        ('secret', 'exchange-dav-tls-' + disk.sid, disk.ns),
        ('networkpolicy', 'exchange-dav-allow-cloud-' + disk.sid, disk.ns),
        ('networkpolicy', 'exchange-dav-allow-' + disk.sid, 'lab-cloud'),
    ]
    check(
        not backend.state.is_symlink()
        and not backend.tls.exists()
        and not backend.tls.is_symlink()
        and not disk.dav_pods(get)
        and all(not get(*name, optional=True) for name in names)
        and cloud.unpublished(disk),
        'mount',
    )


def drained(backend):
    # A previous close can have removed the mount or stopped the pod.
    # Check any surviving IPs after the grant is gone, including during retry.
    disk = backend.disk
    service = disk.find(backend.manifest('service'))
    addresses = [service['spec']['clusterIP']] if service else []
    for pod in disk.dav_pods(get):
        if address := pod.get('status', {}).get('podIP'):
            addresses.append(address)
    connections_idle(addresses, kube)


def close(job, disk, record):
    """Keep the original PVC and all files, including when a prior step timed out."""
    idle(job, job.owner)
    disk.clear_publisher()
    backend = Backend(disk, record['pvc_uid'])
    if not backend.state.exists():
        return confirm_unpublished(backend)
    backend.prepare(create=False)
    current, attached = backend.workload(job)
    job.report('renew')
    drained(backend)
    cloud.close(backend)
    drained(backend)
    idle(job, job.owner)
    job.report('renew')
    if current:
        desired = backend.deployment(experiment_dav.home(job) if attached else None)
        with disk.publisher() as actor:
            drained(backend)
            disk.remove(desired, actor=actor, expected_uid=current['metadata']['uid'])
    for _ in range(60):
        if not disk.dav_pods(get) and not get('deployment', disk.name, disk.ns, optional=True):
            break
        time.sleep(1)
    else:
        raise Guard('mount', retry=True)
    for part in reversed(list(backend.parts())):
        disk.remove(part)
    cloud.remove_ca(disk)
    backend.storage()
