"""Reversible retirement of raw portal sources after compressed delivery is verified."""

from datetime import datetime, timezone
import gzip
import json
import re

import archive_disk
import portal_assets as portal
from portal_assets import NS
from portal_encoding import decode, decode_one, LIMIT
from portal_manifest import verify_catalog
from portal_mounts import PREFIX, RELEASE, SERVER_MAP, layout
from release_bundle import k, require
from release_cache import GRACE, WORKLOADS, old_enough, remove_configmap
import release_files
from release_inventory import inspect, MIB

ARCHIVE = archive_disk.ROOT / 'portal-releases'


def reserve(names):
    budget = inspect(k)
    missing = set(names) - budget.portals
    growth = sum(budget.growth(key, 1) for key in missing)
    require(growth <= budget.remaining, 'insufficient release cache headroom')
    print('PASS release cache headroom, missing maps', len(missing),
          'peak upper bound MiB', (budget.upper_bound + growth) / MIB, flush=True)
    return frozenset(names)


def preserve(label, files):
    require(RELEASE.fullmatch(label), 'unexpected archive name')
    archive_disk.check_volume()
    ARCHIVE.mkdir(mode=0o700, exist_ok=True)
    archive_disk.check_private(ARCHIVE)
    data = json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    require(len(data) < LIMIT, 'oversized raw release')
    path = ARCHIVE / (label + '.json.gz')
    if not path.exists():
        release_files.preserve(path, gzip.compress(data, compresslevel=9, mtime=0))
    require(load(label) == files, 'raw release archive mismatch')


def load(label):
    require(RELEASE.fullmatch(label), 'unexpected archive name')
    archive_disk.check_volume()
    archive_disk.check_private(ARCHIVE)
    raw = release_files.read(ARCHIVE / (label + '.json.gz'), LIMIT)
    return json.loads(decode_one(raw, LIMIT))


def raw_releases(plan, *, save=False):
    """Use disk only for already migrated sources. Verify the entire closure, including duplicates."""
    data = {label: (load(label) if label in plan.compressed else portal.archive(label))
            for label in sorted(plan.releases)}
    verify_catalog(plan.assets, data)
    if save:
        for label, files in data.items():
            preserve(label, files)
        print('PASS offline originals and readback', len(data), flush=True)
    return data


def live(plan):
    if plan.compressed:
        portal.archive(SERVER_MAP)
    bundles = {label: portal.archive(plan.source(label)) for label in sorted(plan.releases)}
    verify_catalog(plan.assets, bundles)
    return bundles


def require_same(plan, before, after):
    """No URL can be dropped, and all HTML/metadata must remain available for rollback."""
    require(set(before) == set(after) == plan.releases, 'release set changed')
    for key, files in after.items():
        require(files.items() <= before[key].items(), 'portal contents changed ' + key)
    verify_catalog(plan.assets, after)


def workloads():
    data = json.loads(k('get', WORKLOADS, '-n', NS, '-o', 'json', '--request-timeout=12s'))
    require(not data['metadata'].get('continue'), 'incomplete portal workload inventory')
    items = data['items']
    require(all(obj['metadata']['namespace'] == NS and obj.get('spec') for obj in items),
            'invalid portal workload')
    deploy, = [obj for obj in items if obj['kind'] == 'Deployment' and obj['metadata']['name'] == NS]
    spec, status, meta = deploy['spec'], deploy['status'], deploy['metadata']
    require(not meta.get('deletionTimestamp') and status['observedGeneration'] == meta['generation']
            and spec['replicas'] == status['replicas'] == status['updatedReplicas'] == status['availableReplicas'] == 1
            and spec['strategy'] == {'type': 'RollingUpdate', 'rollingUpdate': {'maxUnavailable': 0, 'maxSurge': 1}}
            and spec['revisionHistoryLimit'] == 3, 'deployment not stable or rollback policy changed')
    return deploy, items


def references(items):
    # Only an exact raw name counts. Even a volume name or a reference in a
    # scaled-to-zero ReplicaSet, dormant job or sidecar protects the original.
    return {name for item in items for name in
            re.findall(r'"(' + RELEASE.pattern + ')"', json.dumps(item['spec']))}


def unchanged(before):
    deploy, items = workloads()
    require(before['spec'] == deploy['spec'] and
            all(before['metadata'][key] == deploy['metadata'][key] for key in ('uid', 'generation')),
            'portal changed before retirement')
    return references(items)


def eligible(plan, raw, protected, cutoff):
    existing = inspect(k).portals
    targets = {}
    for label in sorted((plan.compressed & existing) - protected):
        doc = json.loads(k('-n', NS, 'get', 'cm', label, '-o', 'json'))
        meta = doc['metadata']
        require(not meta.get('ownerReferences') and not meta.get('finalizers')
                and decode(doc, NS, label) == raw[label] == load(label), 'original changed before retirement')
        if old_enough(meta, cutoff):
            targets[label] = {field: meta[field] for field in ('uid', 'resourceVersion')}
    return targets


def size(bundles):
    return sum(len(value.encode()) for files in bundles.values() for value in files.values())


def baseline(plan, entries):
    require(plan.active == entries[-1] and set(entries) <= plan.releases,
            'unexpected portal baseline for one-time compression migration')


def remaining_originals(plan, compressed):
    """Newer releases were born compressed. Only raw objects left from migration need a disk copy."""
    pending = plan.compressed & inspect(k).portals
    raw = {**compressed, **{label: load(label) for label in pending}}
    verify_catalog(plan.assets, raw)
    return raw


def retire(entries, *, apply, successor=None):
    deploy, items = workloads()
    plan = layout(deploy['spec']['template'])
    deferred = plan.active != entries[-1] and plan.active == successor
    if deferred:
        require(set(entries) <= plan.releases, 'original releases missing after portal upgrade')
    else:
        baseline(plan, entries)
    require(plan.compressed == plan.releases, 'compression incomplete')
    compressed = live(plan)
    raw = remaining_originals(plan, compressed) if deferred else raw_releases(plan)
    require_same(plan, raw, compressed)
    portal.verify_files(plan, compressed)
    targets = eligible(plan, raw, references(items), datetime.now(timezone.utc) - GRACE)
    print('Verified unused originals', len(targets), 'payload bytes', size({k: raw[k] for k in targets}), flush=True)
    for label, precondition in targets.items():
        remove_configmap(NS, label, precondition, dry=True)
    if not apply:
        return
    for label, precondition in targets.items():
        require(label not in unchanged(deploy), 'source referenced again, retirement stopped')
        require(portal.archive(PREFIX + label) == compressed[label] and load(label) == raw[label],
                'current copies changed')
        remove_configmap(NS, label, precondition, dry=False)
    require(not targets.keys() & inspect(k).portals, 'retirement not confirmed')
    # Prove that the actual deleted records could be recreated on this API.
    # The original migration can be reversed as a whole. Successors only
    # support restoring the retired duplicates; normal rollback uses gzip.
    names = reserve(targets if deferred else raw.keys())
    for label in targets:
        portal.archive(label, raw[label], dry=True, reserved=names)
    require_same(plan, raw, live(plan))
    portal.verify_files(plan, compressed)
    print('PASS archived raw sources, restoration preview and www', len(targets), flush=True)
