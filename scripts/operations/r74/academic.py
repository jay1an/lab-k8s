"""Refresh optional navigation hints only. Permissions stay in Nextcloud and Policy."""
import argparse
from collections import Counter
import fcntl
import json
from pathlib import Path
import runpy
import subprocess
import sys
from uuid import UUID

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS / 'r71'))
DIRECTORY = OPS.parents[1] / 'target/r71'

NAME = "lab-academic-navigation"
NS = "lab-policy"
LABEL = "lab.example/purpose"
CONTEXT = 'kubernetes-admin@lab-gpu-cloud'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def project(subjects, groups):
    # Names are only for matching presentation hints from the two directories.
    # Deny ambiguous matches and never use this table as authorization.
    members = {}
    for role, rows in groups.items():
        for row in rows:
            if not row['enabled']:
                continue
            uid, flags = members.setdefault(row['username'], (row['id'], set()))
            require(row['id'] == uid, 'identity collision')
            flags.add(role)
    result = {}
    names = set()
    for item in subjects:
        person = item['subject']
        if person['status'] != 'active':
            continue
        uid = str(UUID(person['coder_user_id']))
        name = person['username']
        require(name and name not in names and uid not in result, 'duplicate account')
        names.add(name)
        if name in members:
            roles = members[name][1]
            result[uid] = 'both' if len(roles) == 2 else next(iter(roles))
    return result


def hints(svc):
    identity = svc.p.identity
    admin, = [a for a, _ in identity.cloud['accounts']() if a['username'] == 'r8-admin']
    with svc.tpl.w.login(admin) as session:
        roster = identity.api(session, svc.p.platform + '/admin/users?limit=100')
        require(not roster.get('next_cursor'), 'only a partial roster was returned')
    idp = runpy.run_path(str(OPS / 'nextcloud-idp-stage.py'))
    call, root = idp['admin_api'](), idp['REALM']
    require(root == '/admin/realms/lab-candidate', 'unexpected realm')
    groups = call('GET', root + '/groups?max=100')
    table = {}
    for role in ('student', 'teacher'):
        group, = [g for g in groups if g['path'] == '/lab-' + role + 's']
        path = root + '/groups/' + str(UUID(group['id'])) + '/members?max=101'
        table[role] = call('GET', path)
        require(len(table[role]) <= 100, 'incomplete group')
    entries = project(roster['items'], table)
    require(entries.get(svc.owner) == 'student' and entries.get(admin['coder_user_id']) in ('teacher', 'both'),
            'known navigation fixtures missing')
    print('Matched active accounts', dict(Counter(entries.values())))
    return entries


def run(mode):
    from backend import svc
    require(svc.k('config', 'current-context') == CONTEXT, 'unexpected cluster')
    entries = hints(svc)
    args = ['kubectl', '--context', CONTEXT, '-n', NS]
    old = subprocess.check_output(args + ['get', 'configmap', NAME, '--ignore-not-found', '-o', 'json'])
    meta = dict(name=NAME, namespace=NS, labels={LABEL: NAME})
    if old:
        value = json.loads(old)
        require(value['metadata'].get('labels') == meta['labels'] and not value.get('binaryData')
                and not value['metadata'].get('ownerReferences'), 'unmanaged map')
        if value['data'] == entries:
            print('PASS display hints up to date')
            return
        meta['resourceVersion'] = value['metadata']['resourceVersion']
    require(mode == 'sync', 'display hints need synchronization')
    obj = dict(apiVersion='v1', kind='ConfigMap', metadata=meta, data=entries)
    action = 'replace' if old else 'create'
    saved = subprocess.check_output(args + [action, '-f', '-', '-o', 'json'], input=json.dumps(obj).encode())
    require(json.loads(saved)['data'] == entries, 'display hints changed')
    print('PASS synchronized. No permission or directory edits.')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=('check', 'sync'))
    args = ap.parse_args()
    DIRECTORY.mkdir(exist_ok=True, parents=True)
    with (DIRECTORY / 'backend.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.action)
