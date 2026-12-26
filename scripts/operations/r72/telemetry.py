"""Release the Resources reader or the collectors independently.

Verification covers the entire fleet. A reader rollback must not roll back a
healthy collector or change GPU workloads. Both use the same release budget.
"""

import argparse
import copy
import json
import os
from pathlib import Path
import sys
import time

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS))
from compute_fleet import NODES
from lab_health import age_seconds, gpu
from maintenance_lock import maintenance
from r58 import build
from r72.hardware import (
    PREVIOUS_READER,
    PREVIOUS_READER_SOURCE,
    READER,
    READER_SOURCE,
    SENSOR,
    SENSOR_SOURCE,
)
from release_inventory import check_growth
from release_bundle import Release, context, current, deploy, k, require

READER_NODE = 'lab-control-02'
SENSOR_IMAGE = (
    'localhost/lab-gpu-collector@sha256:30bc454c8f80093f65cc713dc68cc130ddc74f6b4ea391019552c40ea99c5b1c'
)
SHELL_COMPUTE = 'lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed'
SHELL_CONTROL = (
    'localhost/lab-policy@sha256:10bc5df1a39b5283cbcda23bb8a6835f08d761384d77b11b489630b4648bfcec'
)
RESOURCES = 'lab-resources'
KEY = 'lab.example/binary-sha256'


def digest(template):
    return template['metadata'].get('annotations', {}).get(KEY)


def prior(ns, name, expected):
    """Use only the original ReplicaSet belonging to this live deployment."""
    uid = k('-n', ns, 'get', 'deployment', name, '-o', 'jsonpath={.metadata.uid}')
    choices = []
    for rs in json.loads(k('-n', ns, 'get', 'rs', '-o', 'json'))['items']:
        if not any(
            ref.get('controller') and ref['uid'] == uid for ref in rs['metadata'].get('ownerReferences', [])
        ):
            continue
        template = rs['spec']['template']
        if digest(template) == expected:
            template['metadata']['labels'].pop('pod-template-hash', None)
            choices.append(
                (int(rs['metadata']['annotations']['deployment.kubernetes.io/revision']), template)
            )
    require(choices, 'previous release missing')
    return max(choices, key=lambda item: item[0])[1]


def verify_sample(name, details, previous, seen):
    node = NODES[name]
    error = 'no new telemetry'
    for _ in range(44):
        cm = json.loads(k('-n', RESOURCES, 'get', 'cm', name, '-o', 'json'))
        if cm['metadata']['resourceVersion'] != previous:
            sample = json.loads(cm['data']['sample'])
            if details:
                error = gpu.problem(sample, 65, node, seen)
            else:
                # Only the legacy collector rollback emits no GPU details.
                cards = sample.get('gpus', [])
                valid = (
                    age_seconds(sample.get('observedAt')) < 65
                    and len(cards) == node.cards
                    and all(not c.get('details') for c in cards)
                )
                error = '' if valid else 'unexpected legacy telemetry'
            if not error:
                print('PASS', name, node.cards, 'GPU samples')
                return
        time.sleep(1)
    raise RuntimeError(f'{name}: {error}')


def change(node, action, seen):
    sensor = node != READER_NODE
    ns = 'lab-gpu-telemetry' if sensor else RESOURCES
    name = 'gpu-collector-' + node if sensor else RESOURCES
    component = 'collector' if sensor else RESOURCES
    before = current(ns, name)
    (container,) = before['spec']['containers']
    require(
        before['spec']['nodeSelector']['kubernetes.io/hostname'] == node and container['name'] == component,
        'wrong target',
    )
    if sensor:
        require(
            container['image'] == SENSOR_IMAGE
            and before['spec']['runtimeClassName'] == 'nvidia'
            and before['spec']['serviceAccountName'] == 'gpu-collector',
            'unexpected collector',
        )
    else:
        require(
            container['image'].startswith('localhost/lab-resources@sha256:')
            and before['spec']['initContainers'][0]['image'] == SHELL_CONTROL,
            'unexpected Resources reader',
        )
    new, old = (SENSOR, None) if sensor else (READER, PREVIOUS_READER)
    restore = action in ('restore', 'check-restore')
    target = old if restore else new
    revision = SENSOR_SOURCE if sensor else PREVIOUS_READER_SOURCE if restore else READER_SOURCE
    require(digest(before) in (new, old), 'unrecognized running release')
    previous = None

    def check():
        require(digest(current(ns, name)) == target, 'wrong running release')
        if sensor:
            verify_sample(node, not restore, previous, seen)
        else:
            endpoints = json.loads(
                k(
                    '-n',
                    ns,
                    'get',
                    'endpointslices',
                    '-l',
                    'kubernetes.io/service-name=' + name,
                    '-o',
                    'json',
                )
            )['items']
            require(
                any(p.get('conditions', {}).get('ready') for e in endpoints for p in e['endpoints']),
                'Resources endpoint unavailable',
            )
        print('PASS', name, 'previous' if restore else revision[:12])

    if digest(before) == target or action == 'verify':
        return check()
    dry = action in ('check', 'check-restore')
    if target is None:
        # Only the original collector ran directly from its image.
        after = prior(ns, name, old)
        (app,) = after['spec']['containers']
        require(
            container['image'] == app['image']
            and container.get('env') == app.get('env')
            and after['spec']['nodeSelector'] == before['spec']['nodeSelector'],
            'previous settings changed',
        )
    else:
        filename = ('gpu-collector' if sensor else RESOURCES) + '-' + revision[:12]
        output = build.target / filename
        if not output.exists():
            build.build(RESOURCES, revision, collector=sensor)
        pack = Release(ns, component, output.read_bytes(), target)
        after = pack.template(before)
        (installer,) = after['spec']['initContainers']
        installer['image'] = SHELL_COMPUTE if sensor else SHELL_CONTROL
        if sensor:
            # No GPU, service access or pod-resources volume in the unpack step.
            installer['env'] = [{'name': 'NVIDIA_VISIBLE_DEVICES', 'value': 'void'}]
        check_growth(k, pack.key, len(pack.parts))
        pack.install(dry=dry)
    deploy(ns, name, before, after, check, dry=True)
    if dry:
        return
    if target is not None:
        smoke = copy.deepcopy(after)
        smoke['spec']['containers'][0]['image'] = installer['image']
        reason = 'NODE_NAME is required' if sensor else 'LAB_RESOURCES_READ_TOKEN must be at least'
        pack.smoke(
            smoke,
            [
                '/bin/sh',
                '-ec',
                'out=$(/opt/lab-release/app 2>&1) && exit 1\n'
                'case "$out" in *"' + reason + '"*) exit 0;; *) exit 1;; esac',
            ],
        )
    if action == 'stage':
        return
    if sensor:
        previous = k('-n', RESOURCES, 'get', 'cm', node, '-o', 'jsonpath={.metadata.resourceVersion}')
    deploy(ns, name, before, after, check)


def run(action, component='reader'):
    require(k('config', 'current-context') == context, 'cluster mismatch')
    seen = set()
    if component == 'collectors' or action == 'verify':
        for node in NODES:
            change(node, action, seen)
    if component == 'reader' or action == 'verify':
        change(READER_NODE, action, seen)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        'action', choices=['check', 'stage', 'release', 'check-restore', 'restore', 'verify']
    )
    parser.add_argument('--component', choices=['reader', 'collectors'], default='reader')
    args = parser.parse_args()
    target = OPS.parents[1] / 'target'
    for subdir in ('r71', 'r72'):
        (target / subdir).mkdir(parents=True, exist_ok=True)
    with maintenance(target / 'r71/backend.lock', target / 'r72/telemetry.lock'):
        run(args.action, args.component)


if __name__ == '__main__':
    main()
