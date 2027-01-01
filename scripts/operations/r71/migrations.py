"""Version-specific readiness and rollback rules. Keep deployment mechanics separate."""

import copy
import subprocess
import sys
from pathlib import Path

import training_catalog
from r71 import location_access, rollout_tools
from r71 import service_compatibility as compatibility
from r71.account_checks import verify_api
from r71.cluster_checks import bindings, enrollment_ready, read, verify_daily
from r71.service_state import NAMESPACES as ns
from r71.service_state import both, runtime, step
from r71.versions import STATES, training_source
from r75 import disk_release
from r79 import student_access
from release_bundle import k, require

OPS = Path(__file__).resolve().parents[1]


def check_consumer(state, action):
    if state.per_task_training and state.project_volumes:
        from r79.consumer import runtime_transition

        runtime_transition(state.controller.digest, action)


def prerequisites(templates, left, right, action):
    if right.hardware:
        require(
            training_catalog.compatible(training_source(right.api), training_source(right.controller)),
            'update the controller to support all published training environments first',
        )
    if right.mounted_disks:
        disk_release.ensure(k, action)
    if left.personal_views and not right.personal_views:
        require_legacy_dav()
    if right.daily_homes and right.enrollment:
        verify_daily(templates[runtime])
    if right.enrollment:
        enrollment_ready(templates, check_accounts=action != 'release')
    check_consumer(right, 'verify' if action == 'release' else 'check')
    # Discover incompatible data even during a dry run, before staging a bundle.
    # The release checks again immediately before the write.
    compatibility.check_move(k, left, right)
    if right.member_names and not left.member_names:
        # Accounts without a name use an explicit handle. Only the new
        # paper directory keeps those accounts in draft-only mode.
        subprocess.run(
            [sys.executable, '-IBu', OPS / 'cloud_release.py', 'installed'], check=True, timeout=60
        )
    if right.services:
        student_access.ensure(k, action)
    if right.home_locations:
        location_access.ensure(k, action, ns[runtime], templates[runtime])
    if left.trial and right.services and not right.trial:
        student_access.require_acceptance(k, rollout_tools.DIRECTORY.parent / 'r79-operator')


def verify_member_directory(left, right, action):
    if not left.members and right.members and action == 'release':
        subprocess.run([sys.executable, '-IBu', OPS / 'r77/directory.py', 'verify'], check=True, timeout=90)


def expected_bindings(baseline, left, right):
    """Only the per-service CPU limit changes, never its request or any PVC."""
    if left.dav_burst == right.dav_burst:
        return baseline
    expected = copy.deepcopy(baseline)
    if left.dav_burst:
        for kind in ('deployments', 'pods'):
            for obj in read(kind, '-A', '-l', 'app=lab-exchange-dav')['items']:
                spec = obj['spec'] if kind == 'pods' else obj['spec']['template']['spec']
                (container,) = spec['containers']
                require(
                    container['resources']['limits']['cpu'] == '250m', 'restore DAV limits before downgrade'
                )
    for owner, data in expected.items():
        meta = read('namespace', 'coder-u-' + owner)['metadata']
        require(meta['annotations']['lab.example/exchange-phase'] == 'ready', 'exchange phase changed')
        raw = data['hard']['limits.cpu']
        milli = int(raw[:-1]) if raw.endswith('m') else int(raw) * 1000
        milli += 750 if right.dav_burst else -750
        data['hard']['limits.cpu'] = f'{milli}m' if milli % 1000 else str(milli // 1000)
    return expected


def require_legacy_dav():
    # Stop a rollback while any owner still depends on the new admission path.
    # Zero-replica history also participates in accounting. A legacy controller
    # cannot attribute a template that contains the Home mount.
    for kind in ('deployments', 'replicasets', 'pods'):
        for item in read(kind, '-A', '-l', 'app=lab-exchange-dav')['items']:
            spec = item['spec'] if kind == 'pods' else item['spec']['template']['spec']
            require(
                not spec.get('initContainers') and len(spec['volumes']) == 3,
                'disable Cloud views, restore DAV and retire inactive DAV history before downgrade',
            )


def verify(name, baseline):
    svc = rollout_tools.services()
    state = STATES[name]
    templates = both()
    require(step(templates) == name, 'unexpected release')
    if state.mounted_disks:
        disk_release.ensure(k, 'verify')
    if state.services:
        student_access.ensure(k, 'verify')
    if state.daily_homes and state.enrollment:
        verify_daily(templates[runtime])
    if state.home_locations:
        location_access.ensure(k, 'verify', ns[runtime], templates[runtime])
    if state.enrollment:
        enrollment_ready(templates, check_accounts=False)
    svc.runtime_health(state.controller.digest)
    check_consumer(state, 'verify')
    svc.gateway_ready(state.api.digest)
    if state.independent_requests:
        compatibility.verify_requests(k)
    if state.member_names:
        compatibility.verify_member_schema(k)
    if state.resource_templates:
        compatibility.verify_resources(k, state.resource_schema)
    verify_api(state, check_accounts=state.enrollment)
    require(bindings() == baseline, 'storage or quota changed')
    print('PASS verified step', name)
