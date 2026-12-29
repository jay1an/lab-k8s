"""Read only Longhorn/Kubernetes metadata and feed it to an isolated Runtime collector.

The original binding and backup evidence stay in memory. There is no Policy
client, credential lookup, access to storage contents or backup trigger here.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'scripts/operations'), str(ROOT / 'scripts/review')]
from local import scratch
from lab_health.cluster import Cluster
from lab_health.storage import LONGHORN

JOB = 'coder-home-daily'
PREFIX = '/apis/longhorn.io/v1beta2/namespaces/' + LONGHORN + '/'


def manual_receipts(items, snapshots, objects):
    """Replay retained pairs only. Old snapshots can expire before the backup."""
    for row in items:
        name = row['metadata']['name']
        status = row['status']
        if not name.startswith('home-backup-') or status.get('state') != 'Completed':
            continue
        backup_id = name.removeprefix('home-backup-')
        snapshot = 'home-snap-' + backup_id
        if snapshot not in snapshots:
            continue
        snap = snapshots[snapshot]
        objects[PREFIX + 'snapshots/' + snapshot] = snap
        objects[PREFIX + 'backups/' + name] = row
        yield {
            'ID': backup_id,
            'Source': snap['status']['creationTime'],
            'Completed': status['backupCreatedAt'],
        }


def cases(kube, include_manual=False, include_locations=False):
    snapshots = {}
    if include_manual:
        snapshots = {
            row['metadata']['name']: row
            for row in kube.get('snapshots.longhorn.io', '-n', LONGHORN)['items']
        }
    replicas = {}
    if include_locations:
        for r in kube.get('replicas.longhorn.io', '-n', LONGHORN)['items']:
            replicas.setdefault(r['spec']['volumeName'], []).append(r)
    job = kube.get('recurringjobs.longhorn.io', JOB, '-n', LONGHORN)
    volumes = kube.get('volumes.longhorn.io', '-n', LONGHORN)['items']
    backups = kube.get('backups.longhorn.io', '-n', LONGHORN)['items']
    for volume in volumes:
        labels = volume['metadata'].get('labels', {})
        if labels.get('recurring-job-group.longhorn.io/coder-home') != 'enabled':
            continue
        name = volume['metadata']['name']
        binding = volume['status']['kubernetesStatus']
        ns, claim, pv = (binding[k] for k in ('namespace', 'pvcName', 'pvName'))
        if (
            not re.fullmatch('coder-u-[0-9a-f-]{36}', ns)
            or claim != 'home-' + ns.removeprefix('coder-u-').replace('-', '')
            or not re.fullmatch('[a-z0-9][a-z0-9.-]+', pv)
        ):
            raise ValueError('unrecognized daily Home binding')
        items = [b for b in backups if b['status'].get('volumeName') == name]
        successful = [
            datetime.fromisoformat(row['status']['backupCreatedAt'])
            for row in items
            if row['status'].get('state') == 'Completed'
            and (row['status'].get('labels') or {}).get('RecurringJob') == JOB
            and row['status'].get('volumeSize') == volume['spec']['size']
        ]
        if not successful:
            raise ValueError('no completed daily backup at the current size')
        want = max(successful).astimezone(timezone.utc)
        sample = {
            'Target': dict(
                PlatformDaily=True,
                OwnerID=ns.removeprefix('coder-u-'),
                Namespace=ns,
                Claim=claim,
                ObservedAt=datetime.now(timezone.utc).isoformat(),
            ),
            'Objects': {
                f'/api/v1/namespaces/{ns}/persistentvolumeclaims/{claim}': kube.get('pvc', claim, '-n', ns),
                f'/api/v1/persistentvolumes/{pv}': kube.get('pv', pv),
                PREFIX + 'volumes/' + name: volume,
                PREFIX + 'recurringjobs/' + JOB: job,
                PREFIX + 'backups': items,
            },
            'Want': want.strftime('%Y-%m-%dT%H:%M:%S.%fZ'),
        }
        if include_locations:
            sample['Handle'] = name
            sample['Replicas'] = replicas.get(name, [])
        if include_manual:
            sample['PV'] = pv
            sample['Manual'] = list(manual_receipts(items, snapshots, sample['Objects']))
        yield sample


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manual', action='store_true', help='also replay retained manual snapshot/backup pairs')
    parser.add_argument('--locations', action='store_true', help='also verify the current Home replicas')
    args = parser.parse_args()
    os.umask(0o077)
    samples = list(cases(Cluster(), args.manual, args.locations))
    if not samples:
        raise ValueError('no protected Home volumes found')
    with scratch.temporary('home-observer-') as tmp:
        exe = Path(tmp) / 'check'
        subprocess.run(
            ['go', 'test', '-c', '-o', exe, './internal/homebackup'],
            cwd=ROOT / 'services/lab-runtime',
            env=dict(os.environ, TMPDIR=tmp, GOPROXY='off', GOTOOLCHAIN='local'),
            timeout=120,
            check=True,
        )
        subprocess.run(
            [exe, '-test.run=^TestDailyOfflineReadback$', '-test.v'],
            text=True,
            env=dict(HOME=tmp, KUBECONFIG=os.devnull, LAB_TEST_DAILY_STDIN='1'),
            input=json.dumps(samples),
            timeout=40,
            check=True,
        )
    print('PASS current-size daily completion via isolated collector, volumes', len(samples))
    if args.locations:
        print('PASS isolated Home replica placement, volumes', len(samples))
    if args.manual:
        print('Verified retained manual pairs on current volumes', sum(len(row['Manual']) for row in samples))


if __name__ == '__main__':
    main()
