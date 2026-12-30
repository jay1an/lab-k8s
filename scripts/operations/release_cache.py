"""Bound the offline binary cache in etcd without touching a live or rollback template.

Only immutable lab-release parts that match the local build byte for byte
qualify. The original packed executable survives outside Kubernetes. Neither
the archive nor its restore contains credentials, templates or user files.
"""

import argparse
import base64
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from maintenance_lock import maintenance
import archive_disk
import release_files
from release_inventory import MIB, SERVICES, install_program, inventory
from release_bundle import MAX_PACKED, Release, chunk_size, k, require, sha, unpack

TARGET = Path(__file__).resolve().parents[2] / 'target'
ARCHIVE = archive_disk.ROOT / 'service-releases'
WORKLOADS = 'deployments,replicasets,statefulsets,daemonsets,jobs,cronjobs,pods,replicationcontrollers'
GRACE = timedelta(days=1)


@dataclass(frozen=True)
class References:
    workloads: frozenset[str]
    scaled_down_only: frozenset[str]

    @property
    def protected(self):
        return self.workloads | self.scaled_down_only

    def describe(self, items):
        def summary(keys):
            parts = sum(len(items[key]) for key in keys)
            return f'{len(keys)} 组，内容上界 {parts * chunk_size / MIB:g} MiB'

        missing = self.protected - items.keys()
        detail = '当前服务及其他任务引用 ' + summary(self.workloads & items.keys())
        detail += '。仅零副本 ReplicaSet 引用 ' + summary(self.scaled_down_only & items.keys())
        if missing:
            detail += f'。{len(missing)} 组引用未在受管清单中找到'
        return detail


def workloads(app):
    ns = SERVICES[app]
    objects = json.loads(k('get', WORKLOADS, '-n', ns, '-o', 'json', '--request-timeout=12s'))
    require(not objects['metadata'].get('continue'), 'incomplete workload inventory')
    items = objects['items']
    live = [x for x in items if x['kind'] == 'Deployment' and x['metadata']['name'] == app]
    require(len(live) == 1, 'missing service deployment')
    deploy = live[0]
    state = deploy['status']
    require(
        not deploy['metadata'].get('deletionTimestamp')
        and state['observedGeneration'] == deploy['metadata']['generation']
        and 0
        < deploy['spec']['replicas']
        == state['availableReplicas']
        == state['updatedReplicas']
        == state['replicas'],
        'service is not stable',
    )
    require(all(x['metadata']['namespace'] == ns and x.get('spec') for x in items), 'invalid workload')
    return deploy, items


def references(app):
    deploy, items = workloads(app)
    # Include envFrom, projected volumes, init containers, future CronJobs and
    # scaled-to-zero ReplicaSets. Even an incidental match protects the group.
    used, scaled_down = set(), set()
    for obj in items:
        spec = obj['spec']
        keys = set(re.findall(app + '-[0-9a-f]{14}', json.dumps(spec)))
        if obj is deploy:
            require(keys and 'release-parts' in json.dumps(spec), 'missing active release')
        if (
            obj['kind'] == 'ReplicaSet'
            and spec.get('replicas') == 0
            and obj.get('status', {}).get('replicas', 0) == 0
        ):
            scaled_down.update(keys)
        else:
            used.update(keys)
    return References(frozenset(used), frozenset(scaled_down - used))


def matches_local_build(app, data):
    """Compare just the same-size executables. Never recompress old builds."""
    folder = archive_disk.service_programs(TARGET / 'r58')
    for path in sorted(folder.glob(app + '-????????????')):
        if not re.fullmatch(app + '-[a-f0-9]{12}', path.name):
            continue
        info = path.lstat()
        if info.st_size != len(data) or not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            continue
        if release_files.read(path, len(data)) == data:
            return True
    return False


def read_part(ns, key, index):
    return json.loads(
        k('get', 'configmap', f'{key}-{index:02d}', '-n', ns, '-o', 'json', '--request-timeout=10s')
    )


def old_enough(metadata, cutoff):
    """Stop at the first recent part. The last part may need a longer grace period."""
    created = datetime.fromisoformat(metadata['creationTimestamp'])
    require(created.tzinfo is not None, 'missing release timestamp timezone')
    if created <= cutoff:
        return True
    end = (created + GRACE).astimezone(timezone(timedelta(hours=8)))
    print('暂时保留整组，分片', metadata['name'], '最早复查时间', end.isoformat(), flush=True)
    return False


def candidate(app, key, indices, cutoff):
    """Identify one unreferenced release. confirm() rechecks every live part
    and its identity before any archive or deletion can take place.
    """
    ns = SERVICES[app]
    if os.path.lexists(ARCHIVE):
        verify_directory()
    archives = list(ARCHIVE.glob(key + '-*.gz'))
    require(len(archives) <= 1, 'ambiguous previous release archive')
    if archives:
        bundle = restore_bundle(archives[0].name)
        data = unpack(b''.join(bundle.parts))
    else:
        require(indices and indices == set(range(len(indices))), 'unexpected partial release')
        require(len(indices) <= (MAX_PACKED + chunk_size - 1) // chunk_size, 'too many release parts')
        parts = []
        for index in sorted(indices):
            doc = read_part(ns, key, index)
            if not old_enough(doc['metadata'], cutoff):
                return None
            chunk = base64.b64decode(doc['binaryData'][f'chunk-{index:02d}'], validate=True)
            require(0 < len(chunk) <= chunk_size, 'invalid release part size')
            parts.append(chunk)
        packed = b''.join(parts)
        require(key == app + '-' + sha(packed)[:14], 'incomplete or changed release')
        data = unpack(packed)
        bundle = Release(ns, app, packed, sha(data), archived=True)
    require(bundle.key == key, 'release identity mismatch')
    if not matches_local_build(app, data):
        print('Keeping release without matching local build', key)
        return None
    return bundle


def archive_path(bundle):
    return ARCHIVE / (bundle.key + '-' + bundle.digest + '.gz')


def restore_bundle(filename):
    match = re.fullmatch(r'((lab-[a-z]+)-[a-f0-9]{14})-([a-f0-9]{64})\.gz', filename)
    require(match, 'use the exact archive filename')
    key, app, digest = match.groups()
    require(app in SERVICES, 'unexpected service in archive name')
    verify_directory()
    path = ARCHIVE / filename
    packed = release_files.read(path, MAX_PACKED - 1)
    bundle = Release(SERVICES[app], app, packed, digest, archived=True)
    require(bundle.key == key, 'packed release drift')
    return bundle


def verify_directory():
    archive_disk.check_volume()
    release_files.check_directory(ARCHIVE, private=True)
    require(ARCHIVE.stat().st_dev == ARCHIVE.parent.stat().st_dev, 'unexpected release archive mount')


def audit():
    """Verify each locally archived program without touching the cluster."""
    verify_directory()
    counts = Counter()
    for path in sorted(ARCHIVE.glob('*.gz')):
        try:
            bundle = restore_bundle(path.name)
        except (RuntimeError, OSError) as exc:
            raise RuntimeError(f'archive {path.name!r} failed validation') from exc
        counts[bundle.app] += 1
    require(counts, 'no local releases to verify')
    for app, count in sorted(counts.items()):
        print('PASS archived releases', app, count)
    return counts


def preserve(bundle):
    archive_disk.check_volume()
    ARCHIVE.mkdir(exist_ok=True, mode=0o700)
    verify_directory()
    final = archive_path(bundle)
    release_files.preserve(final, b''.join(bundle.parts))
    require(restore_bundle(final.name).parts == bundle.parts, 'cannot reconstruct release')
    print('Verified local restore', final.name, flush=True)


def confirm(bundle, indices, cutoff):
    whole = set(range(len(bundle.parts)))
    # A partially evicted group can be resumed only with an existing archive.
    if indices != whole:
        require(indices and indices < whole and archive_path(bundle).exists(), 'unexpected partial release')
        require(restore_bundle(archive_path(bundle).name).parts == bundle.parts, 'incomplete release backup')
    targets = []
    for index in sorted(indices):
        doc = read_part(bundle.ns, bundle.key, index)
        bundle.verify_part(index, doc)
        meta = doc['metadata']
        require(
            set(meta) == {'name', 'namespace', 'labels', 'uid', 'resourceVersion', 'creationTimestamp'}
            and meta['uid']
            and meta['resourceVersion'],
            'unexpected ownership or metadata',
        )
        if not old_enough(meta, cutoff):
            return []
        targets.append((index, {field: meta[field] for field in ('uid', 'resourceVersion')}))
    return targets


def remove_part(bundle, index, expected, *, dry):
    name = bundle.config_map(index)['metadata']['name']
    remove_configmap(bundle.ns, name, expected, dry=dry)


def remove_configmap(namespace, name, expected, *, dry):
    """Delete one verified, unreferenced object with both identity preconditions."""
    require(re.fullmatch('[a-z0-9-]+', namespace) and re.fullmatch('[a-z0-9-]+', name)
            and set(expected) == {'uid', 'resourceVersion'} and all(expected.values()), 'invalid retirement')
    path = f'/api/v1/namespaces/{namespace}/configmaps/{name}'
    options = dict(apiVersion='v1', kind='DeleteOptions', preconditions=expected)
    if dry:
        path += '?dryRun=All'
        options['dryRun'] = ['All']
    response = json.loads(k('delete', '--raw=' + path, '--filename=-', '--request-timeout=10s', obj=options))
    require(
        response.get('status') == 'Success'
        and response['details']['name'] == name
        and response['details']['uid'] == expected['uid'],
        'unexpected delete acknowledgement',
    )


def evict(bundle, indices, cutoff, *, apply):
    checked = confirm(bundle, indices, cutoff)
    if not checked:
        return 0
    if apply:
        preserve(bundle)
    # All single-deployment services hold the same publication lock. Check references again inside
    # the lock and use UID + resourceVersion for every individual DELETE.
    with maintenance(TARGET / 'r71/backend.lock'):
        require(bundle.key not in references(bundle.app).protected, 'release became active')
        for index, expected in checked:
            remove_part(bundle, index, expected, dry=not apply)
    size = sum(len(bundle.parts[i]) for i, _ in checked)
    print(
        'Retired' if apply else 'Server dry run',
        bundle.key,
        len(checked),
        'parts',
        size,
        'bytes',
        flush=True,
    )
    return size


def cleanup(app, *, apply, only=None):
    items = inventory(app, k)
    refs = references(app)
    candidates = items.keys() - refs.protected
    print(app, refs.describe(items), flush=True)
    print(app, 'groups', len(items), 'unreferenced', len(candidates), flush=True)
    if only is not None:
        # A new version may become eligible while the operator is waiting
        # for the grace period. Never expand a reviewed selection implicitly.
        selected = set(only)
        require(selected and selected <= candidates, 'selected release missing or protected, preview again')
        candidates = selected
    if not candidates:
        return
    cutoff = datetime.now(timezone.utc) - GRACE
    total = 0
    for key in sorted(candidates):
        bundle = candidate(app, key, items[key], cutoff)
        if bundle is not None:
            total += evict(bundle, items[key], cutoff, apply=apply)
    print(app, 'MiB', round(total / 1024**2, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        '--audit', action='store_true', help='Verify local archives offline; no cluster access.'
    )
    action.add_argument('--prune', choices=list(SERVICES))
    action.add_argument('--restore', metavar='ARCHIVE_FILENAME')
    parser.add_argument('--only', action='append', metavar='RELEASE_KEY',
                        help='With --prune, restrict to an exact unreferenced group. Repeat to select more.')
    parser.add_argument('--apply', action='store_true', help='Default is server dry-run only.')
    args = parser.parse_args()
    if args.only and not args.prune:
        parser.error('--only requires --prune')
    if args.audit:
        if args.apply:
            parser.error('--audit is read-only')
        audit()
        return
    (TARGET / 'r71').mkdir(exist_ok=True, parents=True)
    if args.restore:
        bundle = restore_bundle(args.restore)
        with maintenance(TARGET / 'r71/backend.lock'):
            install_program(k, bundle, dry=not args.apply)
    else:
        cleanup(args.prune, apply=args.apply, only=args.only)


if __name__ == '__main__':
    main()
