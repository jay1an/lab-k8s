"""Refresh optional navigation hints only. Permissions stay in Nextcloud and Policy."""
import argparse
from collections import Counter
import fcntl
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode
from uuid import UUID

OPS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(OPS / 'r71'), str(OPS)]
from keycloak_admin import admin_api
from member_contract import REALM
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
        else:
            # Explicitly distinguish a removed role from an account that
            # first logged in after the last complete directory sync.
            result[uid] = 'none'
    return result


def roster_rows(get):
    """Follow Policy cursors. A partial page must not replace the current map."""
    rows, cursors, owners = [], set(), set()
    query = {'limit': 100}
    while True:
        result = get('/admin/users?' + urlencode(query))
        require(isinstance(result, dict) and 'next_cursor' in result, 'invalid roster')
        page, cursor = result.get('items'), result['next_cursor']
        require(isinstance(page, list) and 0 < len(page) <= query['limit'], 'incomplete roster')
        for row in page:
            try:
                owner = row['subject']['coder_user_id']
                uid = UUID(owner)
            except (AttributeError, KeyError, TypeError, ValueError):
                raise ValueError('invalid roster owner') from None
            require(uid.int and str(uid) == owner and owner not in owners, 'incomplete roster')
            owners.add(owner)
        rows.extend(page)
        if cursor is None or cursor == '':
            return rows
        require(isinstance(cursor, str) and cursor not in cursors, 'incomplete roster')
        cursors.add(cursor)
        query['cursor'] = cursor


def directory_rows(call, path):
    """Read all pages of a Keycloak collection and reject shifted pages."""
    rows, seen = [], set()
    while True:
        page = call('GET', path + '?' + urlencode({'first': len(rows), 'max': 100}))
        require(isinstance(page, list) and len(page) <= 100, 'invalid directory page')
        if not page:
            return rows
        for row in page:
            require(row['id'] and row['id'] not in seen, 'repeated directory entry')
            seen.add(row['id'])
        rows.extend(page)


def hints(svc):
    identity = svc.p.identity
    admin, = [a for a, _ in identity.cloud['accounts']() if a['username'] == 'r8-admin']
    with svc.tpl.w.login(admin) as session:
        roster = roster_rows(lambda path: identity.api(session, svc.p.platform + path))
    call, root = admin_api(), REALM
    require(root == '/admin/realms/lab-candidate', 'unexpected realm')
    groups = directory_rows(call, root + '/groups')
    table = {}
    for role in ('student', 'teacher'):
        group, = [g for g in groups if g['path'] == '/lab-' + role + 's']
        path = root + '/groups/' + str(UUID(group['id'])) + '/members'
        table[role] = directory_rows(call, path)
    entries = project(roster, table)
    require(entries.get(svc.owner) == 'student' and entries.get(admin['coder_user_id']) in ('teacher', 'both'),
            'known navigation fixtures missing')
    print('Matched active accounts', dict(Counter(entries.values())))
    return entries


def run(mode):
    from r71.rollout_tools import services
    svc = services()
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
