"""Bound the revision history of Policy and Runtime without a rollout.

Preview by default. Use --verify for a read-only reconstruction of the
current rollout and all three retained revisions. Prove every
retiring revision can be reconstructed without saving credentials or a
Deployment spec. The controller owns ReplicaSets. Program retention, age
checks and any eventual eviction remain separate in release_cache.
"""

import argparse
import copy
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_cache
from maintenance_lock import maintenance
from release_bundle import k, require
from release_inventory import SERVICES, inventory
from service_images import service_template
from r71.versions import STATES
from r75 import disk_release

TARGETS = ('lab-policy', 'lab-runtime')
HISTORY = 3
DEFAULT = 10
LIMIT = 'revisionHistoryLimit'
HASH_LABEL = 'pod-template-hash'
RESTART = 'kubectl.kubernetes.io/restartedAt'


def revision(item):
    value = item['metadata']['annotations']['deployment.kubernetes.io/revision']
    require(re.fullmatch('[1-9][0-9]*', value), 'invalid revision')
    return int(value)


def template(item):
    """Strip only the controller's ReplicaSet hash and known API defaults."""
    result = copy.deepcopy(item['spec']['template'])
    if item['kind'] == 'ReplicaSet':
        label = result['metadata']['labels'].pop(HASH_LABEL)
        require(label and label == item['spec']['selector']['matchLabels'][HASH_LABEL], 'wrong selector')
    for init in result['spec'].get('initContainers', []):
        if init['name'] == 'install-release':
            for key, default in (('terminationMessagePolicy', 'File'),
                                 ('terminationMessagePath', '/dev/termination-log')):
                if init.get(key) == default:
                    del init[key]
    return result


def release_key(app, spec):
    installers = [c for c in spec['spec']['initContainers'] if c['name'] == 'install-release']
    require(len(installers) == 1, 'unexpected installer count')
    packed, binary = installers[0]['command'][-2:]
    require(all(re.fullmatch('[0-9a-f]{64}', value) for value in (packed, binary))
            and binary == spec['metadata']['annotations']['lab.example/binary-sha256'], 'invalid release pin')
    return app + '-' + packed[:14]


def policy_mount(expected, current_digest, target_digest):
    # Only the recorded Policy releases define the disk projection boundary.
    # Never infer approval for a mount change from the historical object itself.
    versions = {s.api.digest: s.mounted_disks for s in STATES.values()}
    if current_digest not in versions and target_digest not in versions:
        return
    require(current_digest in versions and target_digest in versions, 'unrecognised Policy revision')
    before, after = versions[current_digest], versions[target_digest]
    disk_release.mount(expected, before)
    if before != after:
        disk_release.mount(expected, after, change=True)


def match_revision(bundle, current, old):
    """A new reader credential can have restarted Policy without changing the binary."""
    expected = service_template(bundle, current)
    if bundle.app == 'lab-policy':
        policy_mount(expected, current['metadata']['annotations']['lab.example/binary-sha256'], bundle.digest)
    historical = template(old)
    for doc in (historical, expected):
        stamp = doc['metadata']['annotations'].pop(RESTART, None)
        if stamp is not None:
            require(datetime.fromisoformat(stamp).tzinfo is not None, 'invalid restart time')
    require(expected == historical, f'revision {revision(old)} has non-binary differences')


@dataclass
class History:
    deployment: dict
    active: dict
    old: list[dict]

    @property
    def retiring(self):
        return self.old[HISTORY:]

    @property
    def identity(self):
        return [(item['metadata']['uid'], item['metadata']['resourceVersion'])
                for item in [self.deployment, self.active, *self.old]]


def inspect(app):
    require(app in TARGETS, 'history management is limited to Policy and Runtime')
    dep, items = release_cache.workloads(app)
    spec, status = dep['spec'], dep['status']
    require(spec[LIMIT] in (DEFAULT, HISTORY) and not spec.get('paused')
            and status.get('terminatingReplicas', 0) == status.get('unavailableReplicas', 0) == 0
            and status['readyReplicas'] == spec['replicas'], 'unexpected history policy or rollout in progress')
    sets = []
    for rs in items:
        if rs['kind'] != 'ReplicaSet':
            continue
        meta = rs['metadata']
        owners = [o for o in meta.get('ownerReferences', []) if o.get('controller')]
        if not any(o['uid'] == dep['metadata']['uid'] for o in owners):
            continue
        state = rs['status']
        require(len(owners) == 1 and owners[0]['kind'] == 'Deployment' and owners[0]['name'] == app
                and not meta.get('deletionTimestamp') and not meta.get('finalizers')
                and state['observedGeneration'] == meta['generation']
                and state.get('terminatingReplicas', 0) == 0 and state['replicas'] == rs['spec']['replicas'],
                'incomplete ReplicaSet reconciliation')
        sets.append(rs)
    sets.sort(key=revision, reverse=True)
    require(sets and len({revision(rs) for rs in sets}) == len(sets), 'missing or duplicate revisions')
    live, *old = sets
    require(revision(live) == revision(dep) and template(live) == template(dep)
            and live['status']['readyReplicas'] == spec['replicas'] == live['spec']['replicas']
            and all(r['spec']['replicas'] == 0 for r in old), 'unexpected serving revisions')
    # Reused ReplicaSets can have an old creation time but a high revision.
    # Do not lower retention across an ambiguous history boundary.
    if len(old) > HISTORY:
        require(max(r['metadata']['creationTimestamp'] for r in old[HISTORY:])
                < min(r['metadata']['creationTimestamp'] for r in old[:HISTORY]),
                'review revision order before changing history')
    return History(dep, live, old)


def reconstruct(app, history, revisions):
    """Check each program once and compare every template, including repeated releases."""
    parts = inventory(app, k)
    now = datetime.now(timezone.utc)
    bundles = {}
    active = template(history.deployment)
    for item in revisions:
        key = release_key(app, template(item))
        if key not in bundles:
            indices = parts.get(key)
            require(indices, f'missing release {key}')
            # This checks availability only. No age exemption for eviction.
            bundle = release_cache.candidate(app, key, indices, now)
            require(bundle is not None and indices == set(range(len(bundle.parts)))
                    and len(release_cache.confirm(bundle, indices, now)) == len(indices),
                    f'cannot restore {key}')
            bundles[key] = bundle
        match_revision(bundles[key], active, item)
        print('Reconstructed revision', revision(item), key, flush=True)
    return list(bundles.values())


def verify_retained(app):
    """Check the live rollback set without a publication lock or any mutation."""
    history = inspect(app)
    require(history.deployment['spec'][LIMIT] == HISTORY and len(history.old) == HISTORY,
            f'expected the current deployment and {HISTORY} retained revisions')
    revisions = [history.active, *history.old]
    bundles = reconstruct(app, history, revisions)
    require(history.identity == inspect(app).identity, 'history changed, rerun verification')
    print('PASS', app, 'templates', len(revisions), 'programs', len(bundles),
          'parts', sum(len(b.parts) for b in bundles), 'read-only')


def patch(app, deployment, target, *, dry):
    """An optimistic patch of one integer. Never send a Pod template or any environment data."""
    require(app in TARGETS and target in (HISTORY, DEFAULT), 'unknown retention target')
    meta = deployment['metadata']
    require(meta['name'] == app and meta['namespace'] == SERVICES[app], 'deployment identity changed')
    ops = [{'op': 'test', 'path': '/metadata/' + key, 'value': meta[key]}
           for key in ('uid', 'resourceVersion', 'generation')]
    ops += [
        {'op': 'test', 'path': '/spec/' + LIMIT, 'value': deployment['spec'][LIMIT]},
        {'op': 'replace', 'path': '/spec/' + LIMIT, 'value': target},
    ]
    changed = json.loads(k('patch', 'deployment', app, '-n', SERVICES[app], '--type=json',
                           '--patch', json.dumps(ops), '--dry-run=' + ('server' if dry else 'none'),
                           '--request-timeout=12s', '-o', 'json'))
    require(changed['metadata']['uid'] == meta['uid']
            and changed['metadata']['namespace'] == SERVICES[app] and changed['metadata']['name'] == app
            and changed['spec'] == {**deployment['spec'], LIMIT: target}, 'unexpected change to deployment')


def configure(app, *, apply=False, reset=False):
    target = DEFAULT if reset else HISTORY
    history = inspect(app)
    previous = history.deployment['spec'][LIMIT]
    if previous == target:
        print(app, LIMIT, target, 'already set')
        return
    print(app, LIMIT, previous, '->', target, flush=True)
    if not reset:
        bundles = reconstruct(app, history, history.retiring)
        if apply:
            for bundle in bundles:
                release_cache.preserve(bundle)
    # Keep slower readback and local archival outside the maintenance lock.
    with maintenance(release_cache.TARGET / 'r71/backend.lock'):
        require(history.identity == inspect(app).identity, 'history changed, rerun preview')
        patch(app, history.deployment, target, dry=True)
        if apply:
            patch(app, history.deployment, target, dry=False)
    print('PASS', 'updated' if apply else 'server preview', app, LIMIT, target,
          'unchanged Pod template. No program chunks removed.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', choices=TARGETS)
    parser.add_argument('--apply', action='store_true', help='Archive before setting the history limit')
    parser.add_argument('--reset', action='store_true',
                        help='Allow ten future revisions again. Cannot recreate old ReplicaSets.')
    parser.add_argument('--verify', action='store_true',
                        help='Read back active and retained templates, program parts and local binaries')
    args = parser.parse_args()
    if args.verify:
        if args.apply or args.reset:
            parser.error('--verify cannot be combined with --apply or --reset')
        verify_retained(args.app)
    else:
        configure(args.app, apply=args.apply, reset=args.reset)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, KeyError, ValueError) as err:
        raise SystemExit(f'Release history check failed: {err}') from None
