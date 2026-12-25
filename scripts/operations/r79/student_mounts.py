"""Converge one private DAV service and exact user-only Nextcloud grants."""

import base64
import json
import sys
import time

import yaml

from student_control import LAB, OPS, STATE, Guard, check, get, kube, uid
from student_identity import idle

# The R50 modules are bound to one verified identity by student_disks.attach.
sys.path.insert(0, str(OPS / 'r76'))
import exchange_cloud_live as cloud
import exchange_dav_live as dav
import exchange_ready as ready
import personal_dav as personal
import views


def mounts():
    service = cloud.external
    return service._named_for_user(service._global_mounts(cloud.occ), ready.b['nc_uid'])


def view(info, action):
    reply = cloud.php(views.CONTROL, [action, info['user'], info['mount_id'], ready.sid])
    check(reply.returncode != 14, 'occupied')
    check(reply.returncode == 0, 'mount', retry=reply.returncode in (15, 16, 19))
    return reply.stdout.strip()


def remove_views(info):
    check(view(info, 'off') == 'off', 'mount')
    time.sleep(views.CONFIG_PROPAGATION)


def verified_mount():
    info = cloud.external.verify_mount(cloud.occ, ready.state)
    check(info['mode'] == 'active' and info['user'] == ready.b['nc_uid'] and info['mount_present'], 'mount')
    return info


def set_views(enabled):
    info = verified_mount()
    if not enabled:
        remove_views(info)
        return
    if view(info, 'enable') == 'enabled':
        time.sleep(views.CONFIG_PROPAGATION)
    check(view(info, 'refresh') == 'active', 'mount', retry=True)


def offer():
    plan = json.loads((ready.state / 'plan.json').read_text())
    if not mounts():
        cloud.external._scope_allow(cloud.occ, plan)
        time.sleep(views.CONFIG_PROPAGATION)
        cloud.external.apply_mount(cloud.occ, ready.state)
        time.sleep(views.CONFIG_PROPAGATION)
    return verified_mount()


def disk_plan(vol, record):
    proof = dict(
        storage_id=vol.sid,
        claim=vol.claim,
        posix_uid=vol.b['posix_uid'],
        capacity_bytes=10 << 30,
        generation=record['generation'],
        phase='ready',
        pvc_uid=record['pvc_uid'],
        volume_handle='pvc-' + record['pvc_uid'],
    )
    check(vol.volume() == (proof['pvc_uid'], proof['volume_handle']) and vol.phase() == 'ready', 'storage')
    return ready.plan(proof)


def publish(job, vol, record):
    import exchange_daily

    dep = disk_plan(vol, record)
    projects = job.settings['projects']
    name = dep['metadata']['name']
    check(name == 'exchange-dav-' + vol.sid and dep['metadata']['namespace'] == vol.ns, 'storage')
    spec = dep['spec']
    spec['template']['spec']['containers'][0]['resources']['limits']['cpu'] = '1'
    job.report('renew')
    personal.controller(vol)
    existing = get('deployment', name, vol.ns, optional=True)
    if existing:
        check(
            existing['metadata']['annotations'][LAB + 'exchange-generation'] == str(record['generation']),
            'changed',
        )
    # Attaching the personal disk is optional. No unselected personal claim
    # remains accessible to the exchange service after a successful downgrade.
    binding = personal.home(vol, job.owner)
    if projects and not existing:
        personal.bundle(vol.ns).install(dry=False)
        dep['spec'] = personal.candidate(spec, binding)
    dav.publish(dep)
    dav.probe()
    identity, current, limit = personal.dav.check(vol, name, job.owner)
    attached = 'initContainers' in current['template']['spec']
    check(limit == '1' and identity[1] != binding[1], 'storage')
    base = personal.prior(current, binding) if attached else current
    if attached != projects:
        if projects:
            personal.bundle(vol.ns).install(dry=False)
        elif mounts():
            remove_views(verified_mount())
        job.report('renew')
        quiet = personal.dav_students.idle_guard(vol, name, limit)
        check(personal.home(vol, job.owner) == binding, 'storage')
        target = personal.candidate(base, binding) if projects else base
        personal.change(vol, name, identity, current, target, quiet)
        dav.probe()
    job.report('renew')
    exchange_daily.policy(
        json.loads((vol.path.parent / 'volume.json').read_text()), True, receipts=STATE.parent
    )
    cloud.install_ca()
    offer()
    set_views(projects)
    check(vol.volume() == identity[:2] and vol.phase() == 'ready', 'storage')


def delete_resource(resource, group, item, *, actor=()):
    """Limit each deletion to one previously matched disposable resource.
    UID preconditions prevent replacement races. Volumes are never accepted.
    """
    allowed = {
        'deployments': 'apis/apps/v1',
        'secrets': 'api/v1',
        'services': 'api/v1',
        'networkpolicies': 'apis/networking.k8s.io/v1',
    }
    meta = item['metadata']
    name, ns = meta['name'], meta['namespace']
    check(
        allowed.get(resource) == group
        and ns in (ready.ns, 'lab-cloud')
        and name.startswith('exchange-dav-')
        and name.endswith(ready.sid)
    )
    path = f'/{group}/namespaces/{ns}/{resource}/{name}'
    request = dict(
        kind='DeleteOptions',
        apiVersion='v1',
        propagationPolicy='Background',
        preconditions={'uid': uid(meta['uid']), 'resourceVersion': meta['resourceVersion']},
    )
    kube(*actor, 'delete', '--raw=' + path, '-f', '-', data=json.dumps(request).encode())


def clean_backend(vol, record):
    name = 'exchange-dav-' + vol.sid
    deployment = get('deployment', name, vol.ns, optional=True)
    if deployment:
        pod = deployment['spec']['template']
        check(
            deployment['metadata']['annotations'][LAB + 'exchange-generation'] == str(record['generation'])
            and pod['metadata']['labels'][LAB + 'storage-id'] == vol.sid
            and pod['spec']['volumes'][0]['persistentVolumeClaim']['claimName'] == vol.claim
            and pod['spec']['containers'][0]['image'] == personal.dav.IMAGE,
            'changed',
        )
        # Use the dedicated DAV publisher for this exact deployment.
        with vol.publisher(dav=True) as actor:
            delete_resource('deployments', 'apis/apps/v1', deployment, actor=actor)
    for _ in range(60):
        if not get('pods', ns=vol.ns, selector=LAB + 'storage-id=' + vol.sid)['items']:
            break
        time.sleep(1)
    else:
        raise Guard('mount', retry=True)
    check(not get('deployment', name, vol.ns, optional=True), 'mount', retry=True)
    for part, files in [
        ('auth', [ready.state / 'auth.json']),
        ('tls', [dav.tls / 'tls.crt', dav.tls / 'tls.key']),
    ]:
        item = get('secret', 'exchange-dav-' + part + '-' + vol.sid, vol.ns, optional=True)
        if item:
            check(
                item['data'] == {f.name: base64.b64encode(f.read_bytes()).decode() for f in files},
                'changed',
            )
            delete_resource('secrets', 'api/v1', item)
    for part in ('service', 'networkpolicy-cloud', 'networkpolicy-dav'):
        template = yaml.safe_load((ready.state / 'manifests' / (part + '.yaml')).read_text())
        kind, meta = template['kind'], template['metadata']
        item = get(kind, meta['name'], meta['namespace'], optional=True)
        if not item:
            continue
        check(
            all(
                item['spec'].get(key, [] if value == [] else None) == value
                for key, value in template['spec'].items()
            ),
            'changed',
        )
        if part == 'service':
            delete_resource('services', 'api/v1', item)
        else:
            delete_resource('networkpolicies', 'apis/networking.k8s.io/v1', item)
    cert = 'exchange-' + vol.sid + '.crt'
    if cert in cloud.occ(['security:certificates']).stdout:
        cloud.occ(['security:certificates:remove', cert])


def close(job, vol, record):
    # Only the signed plan for this student may remove a mount. A local
    # directory with the same display name is not a mount and stays intact.
    idle(job, job.owner)
    if not ready.state.exists():
        check(not mounts() and not get('deployment', dav.name, vol.ns, optional=True), 'mount')
        return
    disk_plan(vol, record)
    plan = json.loads((ready.state / 'plan.json').read_text())
    job.report('renew')
    if mounts():
        info = verified_mount()
        personal.dav_students.idle_guard(vol, dav.name, '1')
        remove_views(info)
        cloud.external.remove_mount(cloud.occ, ready.state)
        time.sleep(views.CONFIG_PROPAGATION)
    if cloud.external._pinned_scope(plan, cloud.occ) and not mounts():
        cloud.external._scope_revoke(cloud.occ, plan)
    check(not mounts() and not cloud.external._pinned_scope(plan, cloud.occ), 'mount')
    idle(job, job.owner)
    job.report('renew')
    clean_backend(vol, record)
    check(vol.volume()[0] == record['pvc_uid'], 'storage')
