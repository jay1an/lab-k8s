"""Bound the offline binary cache in etcd without touching a live or rollback template.

Only immutable lab-release parts that match the local build byte for byte
qualify. The original packed executable survives outside Kubernetes. Neither
the archive nor its restore contains credentials, templates or user files.
"""

import argparse
from datetime import datetime, timedelta, timezone
import gzip
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from maintenance_lock import maintenance
from release_bundle import Release, k, require, sha

TARGET = Path(__file__).resolve().parents[2] / 'target'
ARCHIVE = Path.home() / '.local/state/lab-service-releases'
SERVICES = {'lab-policy': 'lab-policy', 'lab-runtime': 'lab-runtime-system'}
WORKLOADS = 'deployments,replicasets,statefulsets,daemonsets,jobs,cronjobs,pods,replicationcontrollers'
MANAGED = 'app.kubernetes.io/managed-by=lab-release'
GRACE = timedelta(days=1)
MAX_EXECUTABLE = 48 * 1024 * 1024


def inventory(app):
    """Use the server's small table. Never fetch a namespace of binaryData in one list."""
    ns = SERVICES[app]
    rows = k('get', 'cm', '-n', ns, '-l', MANAGED, '--no-headers', '--request-timeout=12s')
    found = {}
    for line in rows.splitlines():
        name = line.split()[0]
        match = re.fullmatch('(' + app + r'-[0-9a-f]{14})-(\d\d)', name)
        if match:
            found.setdefault(match[1], set()).add(int(match[2]))
    return found


def in_use(app):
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
    # Include envFrom, projected volumes, init containers, future CronJobs and
    # scaled-to-zero ReplicaSets. Even an incidental match protects the group.
    used = set()
    for obj in items:
        require(obj['metadata']['namespace'] == ns and obj['spec'], 'invalid workload')
        used.update(re.findall(app + '-[0-9a-f]{14}', json.dumps(obj['spec'])))
    require(used and 'release-parts' in json.dumps(deploy['spec']), 'missing active release')
    return used


def local_builds(app, keys):
    """Keep only the source file index in RAM. Re-read and revalidate at use."""
    result = {}
    for path in sorted((TARGET / 'r58').glob(app + '-????????????')):
        if not re.fullmatch(app + '-[a-f0-9]{12}', path.name):
            continue
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_size > MAX_EXECUTABLE:
            continue
        data = path.read_bytes()
        release = Release(SERVICES[app], app, data, sha(data))
        if release.key in keys:
            result[release.key] = (path, release.digest)
            if result.keys() == keys:
                break
    return result


def archive_path(bundle):
    return ARCHIVE / (bundle.key + '-' + bundle.digest + '.gz')


def restore_bundle(filename):
    match = re.fullmatch(r'((lab-policy|lab-runtime)-[a-f0-9]{14})-([a-f0-9]{64})\.gz', filename)
    require(match, 'use the exact archive filename')
    key, app, digest = match.groups()
    path = ARCHIVE / filename
    require(stat.S_ISREG(path.lstat().st_mode), 'archive must be a regular file')
    with gzip.open(path, 'rb') as f:
        data = f.read(MAX_EXECUTABLE + 1)
    require(len(data) <= MAX_EXECUTABLE, 'executable too large')
    bundle = Release(SERVICES[app], app, data, digest)
    require(bundle.key == key and bundle.packed == sha(path.read_bytes()), 'packed release drift')
    return bundle


def preserve(bundle):
    ARCHIVE.mkdir(parents=True, exist_ok=True, mode=0o700)
    st = ARCHIVE.lstat()
    require(
        stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077,
        'expected private local release archive',
    )
    final = archive_path(bundle)
    if not final.exists():
        with NamedTemporaryFile(dir=ARCHIVE) as pending:
            pending.writelines(bundle.parts)
            pending.flush()
            os.fsync(pending.fileno())
            os.link(pending.name, final)
        directory = os.open(ARCHIVE, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    require(restore_bundle(final.name).parts == bundle.parts, 'cannot reconstruct release')
    print('Verified local restore', final.name, flush=True)


def confirm(bundle, indices, cutoff):
    whole = set(range(len(bundle.parts)))
    # A partially evicted group can be resumed only with an existing archive.
    if indices != whole:
        require(indices and indices < whole and archive_path(bundle).exists(), 'unexpected partial release')
        require(
            restore_bundle(archive_path(bundle).name).parts == bundle.parts, 'incomplete release backup'
        )
    targets = []
    for index in sorted(indices):
        name = bundle.config_map(index)['metadata']['name']
        doc = json.loads(
            k('get', 'configmap', name, '-n', bundle.ns, '-o', 'json', '--request-timeout=10s')
        )
        bundle.verify_part(index, doc)
        meta = doc['metadata']
        require(
            set(meta) == {'name', 'namespace', 'labels', 'uid', 'resourceVersion', 'creationTimestamp'}
            and meta['uid']
            and meta['resourceVersion'],
            'unexpected ownership or metadata',
        )
        if datetime.fromisoformat(meta['creationTimestamp']) > cutoff:
            return []
        targets.append((index, {field: meta[field] for field in ('uid', 'resourceVersion')}))
    return targets


def remove_part(bundle, index, expected, *, dry):
    name = bundle.config_map(index)['metadata']['name']
    path = f'/api/v1/namespaces/{bundle.ns}/configmaps/{name}'
    options = dict(apiVersion='v1', kind='DeleteOptions', preconditions=expected)
    if dry:
        path += '?dryRun=All'
        options['dryRun'] = ['All']
    response = json.loads(
        k('delete', '--raw=' + path, '--filename=-', '--request-timeout=10s', obj=options)
    )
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
    # The same lock is taken by backend.py. Check references again inside
    # the lock and use UID + resourceVersion for every individual DELETE.
    with maintenance(TARGET / 'r71/backend.lock'):
        require(bundle.key not in in_use(bundle.app), 'release became active')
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


def cleanup(app, *, apply):
    items = inventory(app)
    candidates = items.keys() - in_use(app)
    print(app, 'groups', len(items), 'unreferenced', len(candidates), flush=True)
    if not candidates:
        return
    builds = local_builds(app, candidates)
    cutoff = datetime.now(timezone.utc) - GRACE
    total = 0
    for key, (path, digest) in builds.items():
        bundle = Release(SERVICES[app], app, path.read_bytes(), digest)
        require(bundle.key == key, 'local release changed')
        total += evict(bundle, items[key], cutoff, apply=apply)
    print(app, 'MiB', round(total / 1024**2, 2), 'unmatched groups kept', len(candidates - builds.keys()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--prune', choices=list(SERVICES))
    action.add_argument('--restore', metavar='ARCHIVE_FILENAME')
    parser.add_argument('--apply', action='store_true', help='Default is server dry-run only.')
    args = parser.parse_args()
    (TARGET / 'r71').mkdir(exist_ok=True, parents=True)
    if args.restore:
        bundle = restore_bundle(args.restore)
        with maintenance(TARGET / 'r71/backend.lock'):
            bundle.install(dry=not args.apply)
    else:
        cleanup(args.prune, apply=args.apply)


if __name__ == '__main__':
    main()
