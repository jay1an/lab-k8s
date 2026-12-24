"""Roll the two existing collectors one at a time, then the Resources reader.

The old reader ignores added fields. The new reader only sends them to clients
opting in. Leave reservations, live training Pods and Kubernetes RBAC alone.
"""
import argparse
import copy
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sys
import time

OPS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(OPS), str(OPS / 'r58')]
import build
from release_bundle import Release, context, current, deploy, k, require

REVISION = '84c521e118eff0b11fe42401d5273729faf6ab00'
SENSOR = '662c44047b127961b8cdfc9d5af93e0ed1fbbdefba62ad8288cd796e391f8830'
READER = 'b281d8642d1e61b4e1bd30a4f8702bb03b51e7382a6187039c347f5388a4298b'
OLD = '3e4179f74b17b73731619701cb4204ffccb9db27bf34b209876c2c22bc7b0aa8'
SENSOR_IMAGE = 'localhost/lab-gpu-collector@sha256:30bc454c8f80093f65cc713dc68cc130ddc74f6b4ea391019552c40ea99c5b1c'
SHELL_COMPUTE = 'lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed'
SHELL_CONTROL = 'localhost/lab-policy@sha256:10bc5df1a39b5283cbcda23bb8a6835f08d761384d77b11b489630b4648bfcec'
RESOURCES = 'lab-resources'
KEY = 'lab.example/binary-sha256'
NODES = ('lab-t4-01', 'lab-t4-02')


def digest(template):
    return template['metadata'].get('annotations', {}).get(KEY)


def prior(ns, name, expected):
    """Use only the original ReplicaSet belonging to this live deployment."""
    uid = k('-n', ns, 'get', 'deployment', name, '-o', 'jsonpath={.metadata.uid}')
    choices = []
    for rs in json.loads(k('-n', ns, 'get', 'rs', '-o', 'json'))['items']:
        if not any(ref.get('controller') and ref['uid'] == uid for ref in rs['metadata'].get('ownerReferences', [])):
            continue
        template = rs['spec']['template']
        if digest(template) == expected:
            template['metadata']['labels'].pop('pod-template-hash', None)
            choices.append((int(rs['metadata']['annotations']['deployment.kubernetes.io/revision']), template))
    require(choices, 'previous release missing')
    return max(choices, key=lambda item: item[0])[1]


def verify_sample(node, details, previous=None):
    for _ in range(44):
        cm = json.loads(k('-n', RESOURCES, 'get', 'cm', node, '-o', 'json'))
        sample = json.loads(cm['data']['sample'])
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(sample['observedAt'])).total_seconds()
        cards = sample.get('gpus', [])
        if (cm['metadata']['resourceVersion'] != previous and -3 <= age <= 65 and len(cards) == 2
                and all(x['model'] == 'Tesla T4' and x['memoryTotalMiB'] == 15360 for x in cards)
                and all(bool(x.get('details', {}).get('driver_cuda')) == details for x in cards)):
            if details:
                for card in cards:
                    values = card['details']
                    require(values.get('driver') and values.get('compute_capability') == '7.5', 'card details absent')
                    print(node, card['index'], values)
            return
        time.sleep(1)
    raise RuntimeError('no current telemetry for ' + node)


def change(node, action):
    sensor = node != 'lab-control-02'
    ns = 'lab-gpu-telemetry' if sensor else RESOURCES
    name = 'gpu-collector-' + node if sensor else RESOURCES
    component = 'collector' if sensor else RESOURCES
    before = current(ns, name)
    container, = before['spec']['containers']
    require(before['spec']['nodeSelector']['kubernetes.io/hostname'] == node and
            container['name'] == component, 'wrong target')
    if sensor:
        require(container['image'] == SENSOR_IMAGE and before['spec']['runtimeClassName'] == 'nvidia'
                and before['spec']['serviceAccountName'] == 'gpu-collector', 'unexpected collector')
    else:
        require(container['image'].startswith('localhost/lab-resources@sha256:') and
                before['spec']['initContainers'][0]['image'] == SHELL_CONTROL, 'unexpected Resources reader')
    new, old = (SENSOR, None) if sensor else (READER, OLD)
    restore = action in ('restore', 'check-restore')
    target = old if restore else new
    require(digest(before) in (new, old), 'unrecognized running release')
    previous = None

    def check():
        require(digest(current(ns, name)) == target, 'wrong running release')
        if sensor:
            verify_sample(node, not restore, previous)
        else:
            endpoints = json.loads(k('-n', ns, 'get', 'endpointslices', '-l',
                                     'kubernetes.io/service-name=' + name, '-o', 'json'))['items']
            require(any(p.get('conditions', {}).get('ready') for e in endpoints for p in e['endpoints']),
                    'Resources endpoint unavailable')
        print('PASS', name, 'original' if restore else 'R72')

    if digest(before) == target or action == 'verify':
        return check()
    dry = action in ('check', 'check-restore')
    if restore:
        after = prior(ns, name, old)
        app, = after['spec']['containers']
        require(container['image'] == app['image'] and container.get('env') == app.get('env') and
                after['spec']['nodeSelector'] == before['spec']['nodeSelector'], 'previous settings changed')
    else:
        filename = ('gpu-collector' if sensor else RESOURCES) + '-' + REVISION[:12]
        output = build.target / filename
        if not output.exists():
            build.build(RESOURCES, REVISION, collector=sensor)
        pack = Release(ns, component, output.read_bytes(), new)
        after = pack.template(before)
        installer, = after['spec']['initContainers']
        installer['image'] = SHELL_COMPUTE if sensor else SHELL_CONTROL
        if sensor:
            # No GPU, service access or pod-resources volume in the unpack step.
            installer['env'] = [{'name': 'NVIDIA_VISIBLE_DEVICES', 'value': 'void'}]
        pack.install(dry=dry)
    deploy(ns, name, before, after, check, dry=True)
    if dry:
        return
    if not restore:
        smoke = copy.deepcopy(after)
        smoke['spec']['containers'][0]['image'] = installer['image']
        reason = 'NODE_NAME is required' if sensor else 'LAB_RESOURCES_READ_TOKEN must be at least'
        pack.smoke(smoke, ['/bin/sh', '-ec', 'out=$(/opt/lab-release/app 2>&1) && exit 1\n'
                    'case "$out" in *"' + reason + '"*) exit 0;; *) exit 1;; esac'])
    if action == 'stage':
        return
    if sensor:
        previous = k('-n', RESOURCES, 'get', 'cm', node, '-o', 'jsonpath={.metadata.resourceVersion}')
    deploy(ns, name, before, after, check)


def run(action):
    require(k('config', 'current-context') == context, 'cluster mismatch')
    order = [*NODES, 'lab-control-02']
    if action in ('restore', 'check-restore'):
        order.reverse()
    for node in order:
        change(node, action)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'stage', 'release', 'check-restore', 'restore', 'verify'])
    args = parser.parse_args()
    work = OPS.parents[1] / 'target/r72'
    work.mkdir(parents=True, exist_ok=True)
    with (work / 'telemetry.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.action)
