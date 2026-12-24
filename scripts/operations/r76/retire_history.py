"""Retire a superseded zero-replica DAV history object before changing the supported manifest.

Only an exact, inactive copy of the pinned template can be removed. A history
object never grants a running Pod trust. Keep the working legacy revision.
"""
import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import personal_dav as backend
from personal_dav import require, release_bundle
from r71.versions import PILOT_CONTROLLER


def obsolete(row, deployment, template, pods):
    meta = row['metadata']
    dep = deployment['metadata']
    labels = meta.get('labels', {})
    name = meta['name']
    # This copy may have been scheduled in the past. Both actual and desired
    # counts must be exactly zero at its latest observed generation.
    spec, status = row['spec'], row.get('status', {})
    if spec.get('replicas') != 0 or status.get('replicas') != 0:
        return False
    if spec['template']['spec'] != template['spec']:
        return False
    refs = meta.get('ownerReferences', [])
    suffix = labels.get('pod-template-hash', '')
    expected = copy.deepcopy(template)
    expected['metadata']['labels']['pod-template-hash'] = suffix
    require(re.fullmatch('[a-z0-9]{5,12}', suffix) and name == dep['name'] + '-' + suffix
            and meta['namespace'] == dep['namespace'] and not meta.get('deletionTimestamp')
            and len(refs) == 1 and refs[0].get('controller') is True and refs[0].get('kind') == 'Deployment'
            and refs[0]['name'] == dep['name'] and refs[0]['uid'] == dep['uid']
            and status.get('observedGeneration') == meta['generation']
            and not status.get('readyReplicas') and not status.get('availableReplicas')
            and not status.get('terminatingReplicas')
            and spec['template'] == expected and deployment['spec']['template'] != template,
            'unverified historical replica')
    for pod in pods:
        require(not any(ref.get('uid') == meta['uid'] for ref in pod['metadata'].get('ownerReferences', [])),
                'history still owns a pod')
    return True


def retire(meta, dry):
    path = '/apis/apps/v1/namespaces/' + meta['namespace'] + '/replicasets/' + meta['name']
    # Always bind the deletion to the exact object *and* the inspected version.
    # Orphan propagation prevents cascading changes to any other resource.
    options = dict(apiVersion='v1', kind='DeleteOptions', propagationPolicy='Orphan',
                   preconditions={field: meta[field] for field in ('uid', 'resourceVersion')})
    if dry:
        path += '?dryRun=All'
        options['dryRun'] = ['All']
    release_bundle.k('delete', '--raw', path, '-f', '-', obj=options)


def run(username, mode, apply):
    require(mode != 'failed-pilot' or username == 'qa', 'pilot history belongs to QA only')
    vol = backend.select(username)
    backend.controller(vol)
    owner = backend.ACCOUNTS[username]
    binding = backend.home(vol, owner)
    name = 'exchange-dav-' + vol.sid
    identity, active, limit = backend.dav.check(vol, name, owner)
    backend.dav_students.ready(vol, limit)
    if mode == 'failed-pilot':
        prior = backend.prior(active, binding)
        source = PILOT_CONTROLLER.source + ':services/lab-runtime/internal/davrelease/release.json'
        layout = json.loads(subprocess.check_output(['git', 'show', source], cwd=backend.ROOT))
        require(layout['digest'] != backend.LAYOUT['digest'], 'same release')
    else:
        require('initContainers' not in active['template']['spec'], 'restore legacy DAV first')
        prior, layout = active, backend.LAYOUT
    template = backend.candidate(prior, binding, layout)['template']
    dep = vol.get('deployment', name, '-n', vol.ns)
    require(dep['metadata']['uid'] == identity[2] and dep['spec'] == active and
            not dep['metadata'].get('deletionTimestamp'), 'deployment changed')
    pods = vol.get('pods', '-n', vol.ns)['items']
    history = vol.get('rs', '-n', vol.ns)['items']
    old = [r for r in history if obsolete(r, dep, template, pods)]
    require(len(old) <= 1, 'duplicate inactive template')
    if not old:
        print('No matching inactive history')
        return
    meta = old[0]['metadata']
    retire(meta, True)
    print('PASS inactive DAV template, no Pod, verified owner and server dry run', layout['digest'][:12])
    if apply:
        require(backend.dav.check(vol, name, owner) == (identity, active, limit), 'service changed')
        retire(meta, False)
        for _ in range(45):
            current = vol.get('rs', '-n', vol.ns)['items']
            if not any(r['metadata']['name'] == meta['name'] for r in current):
                break
            time.sleep(2)
        else:
            raise RuntimeError('retirement pending, do not downgrade the controller')
        backend.dav_students.ready(vol, limit)
        require(backend.dav.check(vol, name, owner) == (identity, active, limit), 'active service drift')
        print('PASS retired one inactive ReplicaSet. No workload or volume removed.')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username', choices=backend.ACCOUNTS)
    parser.add_argument('mode', choices=('failed-pilot', 'rollback'))
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    backend.LOCK.parent.mkdir(parents=True, exist_ok=True)
    with backend.LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        run(args.username, args.mode, args.apply)
