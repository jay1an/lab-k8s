"""Read the active service pair without importing a deployment or a QA login.

The same checks guard a backend release and a Cloud or Portal rollback.
step() accepts pure Pod templates. Reading both() is an explicit operation.
"""

import copy
from hashlib import sha256

from release_bundle import current, require
from r71.versions import ENROLL, FLAG, HARDWARE, MANAGED, STATES, WEB
from r75 import disk_release
from r77.mounts import member_mount
from r79 import student_access
from verification_accounts import QA_OWNER

runtime = 'lab-runtime'
policy = 'lab-policy'
NAMESPACES = {runtime: 'lab-runtime-system', policy: 'lab-policy'}
OWNER_FLAGS = {runtime: 'LAB_RUNTIME_TRAINING_OWNERS', policy: 'LAB_POLICY_TRAINING_OWNERS'}
VERSION = 'lab.example/binary-sha256'
VERIFICATION_LABELS = 'LAB_POLICY_GPU_VERIFICATION_OWNERS'
# Ordered, comma-separated original training owners, with no newline. Keep their
# identifiers and local binding files out of the read-only release toolchain.
OWNER_SCOPE = '13e0342c566d8b1fd401a21ea249d9627bbd5bc6feba17525cb89715d2a89d3f'


def setting(template, name):
    container, = template['spec']['containers']
    values = [item['value'] for item in container['env'] if item['name'] == name]
    require(len(values) <= 1, 'duplicate setting ' + name)
    return values[0] if values else None


def verification_labels(template, enabled, *, change=False):
    """Tag the known QA owner in reports. Never change any admission flags."""
    env = template['spec']['containers'][0]['env']
    label = dict(name=VERIFICATION_LABELS, value=QA_OWNER)
    if change:
        if enabled:
            env.append(label)
        else:
            env.remove(label)
    actual = [item for item in env if item['name'] == VERIFICATION_LABELS]
    require(actual == ([label] if enabled else []), 'GPU report identity drift')


ACADEMIC = 'lab-academic-navigation'
ROLE_VOLUME = dict(name=ACADEMIC, configMap=dict(name=ACADEMIC, optional=True, defaultMode=420))
ROLE_MOUNT = dict(name=ACADEMIC, readOnly=True, mountPath='/etc/lab-academic')


def role_mount(template, enabled, *, change=False):
    spec = template['spec']
    for entries, item in ((spec['volumes'], ROLE_VOLUME),
                          (spec['containers'][0]['volumeMounts'], ROLE_MOUNT)):
        if change:
            if enabled:
                entries.append(copy.deepcopy(item))
            else:
                entries.remove(item)
        selected = [x for x in entries if x['name'] == ACADEMIC or x.get('mountPath') == '/etc/lab-academic']
        require(selected == ([item] if enabled else []), 'navigation projection drift')


def step(templates, *, members=None):
    require(templates.keys() == NAMESPACES.keys(), 'expected only Policy and Runtime')
    controls = templates[runtime]
    api = templates[policy]
    owners = setting(controls, 'LAB_RUNTIME_HOME_GRACE_OWNERS')
    require(isinstance(owners, str) and sha256(owners.encode()).hexdigest() == OWNER_SCOPE, 'storage scope drift')
    if members is not None:
        require(owners == ','.join(members), 'training bindings changed')
    require(setting(api, 'LAB_POLICY_EXCHANGE_ENABLED') == 'true', 'exchange not enabled')
    require(setting(api, 'LAB_POLICY_GPU_REFRESH_INTERVAL') == '10', 'inventory refresh changed')
    trial = any(item['name'] == student_access.PILOT_ENV for item in api['spec']['containers'][0]['env'])
    for name, state in STATES.items():
        if state.trial != trial:
            continue
        if not all(t['metadata']['annotations'][VERSION] == state.binary(app).digest for app, t in templates.items()):
            continue
        for app, template in templates.items():
            dynamic = state.account_training if app == policy else state.group_controller
            expected = None if dynamic else owners
            require(setting(template, OWNER_FLAGS[app]) == expected, 'training owner scope drift')
        flags = (
            (api, FLAG, state.enabled),
            (api, HARDWARE, state.hardware),
            (controls, MANAGED, state.manages_students),
            (controls, WEB, state.web),
            (api, ENROLL, state.enrollment),
        )
        if any(setting(t, key) != ('true' if enabled else None) for t, key, enabled in flags):
            continue
        verification_labels(api, state.gpu_overview)
        role_mount(api, state.academic)
        disk_release.mount(api, state.mounted_disks)
        member_mount(api, state.members)
        student_access.sync_mount(api, state.services, pilot=state.trial)
        return name
    raise RuntimeError('unrecognized pair of service versions or flag')


def both():
    return {app: current(namespace, app) for app, namespace in NAMESPACES.items()}


def installed():
    return STATES[step(both())]
