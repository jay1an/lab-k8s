"""Filesystem statistics for disks with an existing workspace or Cloud mount.

No walking files, new mounts, remote processes or change to the volumes.
Only the binding fingerprint and counters go into the Policy projection.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import re
import subprocess
from uuid import UUID

NAMESPACE = 'coder-u-'
PREFIX = 'lab.example/'
APPS = 'app in (coder-workspace,lab-exchange-dav)'
MAX_AGE = 180
RETENTION = 7 * 86400
MAX_SAFE = (1 << 53) - 1


@dataclass(frozen=True)
class Binding:
    kind: str
    namespace: str
    claim: str
    uid: str
    volume: str
    created: int

    @property
    def key(self):
        # Shared encoding with httpapi/mounted_disk.go. A reused claim name
        # never makes an old sample apply to the new volume.
        values = ('v1', self.kind, self.namespace, self.claim, self.uid, self.volume)
        return sha256('|'.join(values).encode('ascii')).hexdigest()


def timestamp(value):
    if isinstance(value, str):
        try:
            stamp = datetime.fromisoformat(value)
            if stamp.tzinfo is not None:
                return int(stamp.timestamp())
        except (ValueError, OverflowError, OSError):
            pass
    return 0


def canonical(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value and UUID(value).int != 0
    except ValueError:
        return False


def bindings(claims, volumes):
    pvs = {v['metadata']['name']: v for v in volumes}
    known = []
    for claim in claims:
        meta, spec = claim['metadata'], claim['spec']
        ns, name, uid = meta['namespace'], meta['name'], meta['uid']
        owner = ns.removeprefix(NAMESPACE)
        kind = name.partition('-')[0]
        if (not ns.startswith(NAMESPACE) or not canonical(owner) or not canonical(uid)
                or meta.get('deletionTimestamp') or claim['status']['phase'] != 'Bound'
                or meta.get('labels', {}).get(PREFIX + 'owner-id') != owner
                or kind not in ('home', 'exchange')
                or kind == 'home' and name != 'home-' + UUID(owner).hex
                or kind == 'exchange' and not re.fullmatch('exchange-[0-9a-f]{32}', name)
                or spec.get('storageClassName') != f'lab-{kind}-longhorn'
                or spec.get('accessModes') != ['ReadWriteMany']):
            continue
        volume = spec.get('volumeName')
        pv = pvs.get(volume)
        if not pv or pv['metadata'].get('deletionTimestamp') or pv['status']['phase'] != 'Bound':
            continue
        source = pv['spec']
        ref, csi = source.get('claimRef', {}), source.get('csi', {})
        handle = csi.get('volumeHandle')
        if ((ref.get('namespace'), ref.get('name'), ref.get('uid')) != (ns, name, uid)
                or csi.get('driver') != 'driver.longhorn.io' or not handle
                or source.get('storageClassName') != spec['storageClassName']):
            continue
        # Older imported Home volumes have distinct PV names and CSI handles.
        # Policy stores the PV name for Home and the CSI handle for exchange.
        if kind == 'exchange' and not volume == handle == 'pvc-' + uid:
            continue
        start = timestamp(meta.get('creationTimestamp'))
        if start:
            known.append((Binding(kind, ns, name, uid, volume, start), handle))
    counts = Counter(handle for _, handle in known)
    return {(b.namespace, b.claim): b for b, handle in known if counts[handle] == 1}


def mounts(pods):
    result = set()
    for pod in pods:
        meta, spec = pod['metadata'], pod['spec']
        labels = meta.get('labels') or {}
        status, node = pod['status'], spec.get('nodeName', '')
        ns, uid = meta['namespace'], meta['uid']
        owner = ns.removeprefix(NAMESPACE)
        if (not ns.startswith(NAMESPACE) or not canonical(owner) or not canonical(uid)
                or meta.get('deletionTimestamp') or status.get('phase') != 'Running'
                or not any(c.get('type') == 'Ready' and c.get('status') == 'True' for c in status.get('conditions', []))
                or not re.fullmatch(r'lab-t4-[0-9]+', node)):
            continue
        if labels.get('app') == 'coder-workspace':
            if (labels.get(PREFIX + 'owner-id') != owner or labels.get(PREFIX + 'managed-by') != 'lab-runtime'
                    or not labels.get(PREFIX + 'workspace-id')):
                continue
            home = 'home'
        elif labels.get('app') == 'lab-exchange-dav':
            home = 'personal'
        else:
            continue
        expected = {home: 'home-' + UUID(owner).hex}
        storage = labels.get(PREFIX + 'storage-id', '')
        if re.fullmatch('[0-9a-f]{32}', storage):
            expected['exchange'] = 'exchange-' + storage
        created = timestamp(meta.get('creationTimestamp'))
        if not created:
            continue
        for volume in spec.get('volumes', []):
            alias = volume['name']
            claim = volume.get('persistentVolumeClaim', {}).get('claimName')
            if alias in expected and claim == expected[alias]:
                result.add((node, ns, uid, alias, claim, created))
    return result


def valid(row, now, age):
    fields = {'at', 'total', 'used', 'available', 'files', 'free_files'}
    return (isinstance(row, dict) and row.keys() == fields
            and all(type(x) is int and 0 <= x <= MAX_SAFE for x in row.values())
            and row['at'] > 0 and 0 <= now - row['at'] <= age
            and row['total'] > 0 and row['used'] + row['available'] <= row['total']
            and row['files'] > 0 and row['free_files'] <= row['files'])


def sample(volume):
    return dict(at=timestamp(volume.get('time')), total=volume.get('capacityBytes'), used=volume.get('usedBytes'),
                available=volume.get('availableBytes'), files=volume.get('inodes'), free_files=volume.get('inodesFree'))


def collect(pods, list_pods, query, stats, now):
    first = mounts(pods)
    wanted = bindings(query('pvc', '-A', '-o', 'json')['items'], query('pv', '-o', 'json')['items'])
    current = {}
    for node in sorted({row[0] for row in first}):
        try:
            observed = stats(node)
        except (subprocess.SubprocessError, ValueError):
            continue
        if not isinstance(observed, list):
            continue
        for entry in observed:
            if not isinstance(entry, dict) or not isinstance(entry.get('podRef'), dict):
                continue
            ref = entry['podRef']
            ns, uid = ref.get('namespace'), ref.get('uid')
            for volume in entry.get('volume') or ():
                if not isinstance(volume, dict) or not isinstance(volume.get('pvcRef'), dict):
                    continue
                pvc = volume['pvcRef']
                key = (node, ns, uid, volume.get('name'), pvc.get('name'))
                row = sample(volume)
                if ns == pvc.get('namespace') and valid(row, now, MAX_AGE):
                    current[key] = row
    # The serving pod can be replaced while the Kubelet query is in flight.
    stable = first & mounts(list_pods())
    expected = {(ns, claim) for _, ns, _, _, claim, _ in stable}
    fresh = {}
    for node, ns, uid, alias, claim, start in sorted(stable):
        disk = wanted.get((ns, claim))
        reading = current.get((node, ns, uid, alias, claim))
        if not disk or not reading or reading['at'] < max(start, disk.created):
            continue
        old = fresh.get(disk.key)
        if not old or newer(reading, old):
            fresh[disk.key] = reading
    return {d.key for d in wanted.values()}, len(expected), fresh


def newer(a, b):
    # Multiple pods may see the same filesystem at the same second. Retain
    # one entire reading, resolving ties conservatively. Never sum its sizes.
    def order(row):
        return row['at'], -row['available'], -row['free_files']
    return order(a) > order(b)


def merge(previous, now, live, fresh):
    rows = {key: row for key, row in previous.items() if key in live and valid(row, now, RETENTION)}
    for key, row in fresh.items():
        if key in live and valid(row, now, MAX_AGE) and (key not in rows or newer(row, rows[key])):
            rows[key] = row
    return rows
