"""Confirm immutable identities and close only student sessions on graduation."""

import json
import sys
import time

import requests

from student_control import (
    CONTROL,
    ISSUER,
    LAB,
    OPS,
    ROOT,
    STATE,
    USER,
    check,
    get,
    kube,
    secret,
    service_ip,
    uid,
)

sys.path.insert(0, str(OPS / 'r77'))
import admission
from authority import CLIENT, REALM, GROUP


class Directory:
    """Use the registration client in the lab realm. No master identity in a worker."""

    def __init__(self):
        self.base = 'http://' + service_ip('keycloak', 'lab-idp-candidate') + ':8080'
        self.config = secret(CLIENT)
        self.session = requests.Session()
        self.session.trust_env = False
        self.expiry = 0

    def call(self, method, path, body=None):
        if self.expiry <= time.monotonic():
            result = self.session.post(
                self.base + '/realms/lab-candidate/protocol/openid-connect/token',
                data={
                    'client_id': CLIENT,
                    'client_secret': self.config['client-secret'],
                    'grant_type': 'client_credentials',
                },
                timeout=10,
                allow_redirects=False,
            )
            check(result.status_code == 200, 'credentials', retry=True)
            auth = result.json()
            self.expiry = time.monotonic() + auth['expires_in'] - 15
            self.header = {'Authorization': 'Bearer ' + auth['access_token']}
        result = self.session.request(
            method,
            self.base + REALM + path,
            json=body,
            headers=self.header,
            timeout=15,
            allow_redirects=False,
        )
        check(
            result.status_code == (200 if method == 'GET' else 204),
            'identity' if result.status_code == 404 else 'permission',
            retry=result.status_code >= 500,
        )
        return result.json() if method == 'GET' else None

    def groups(self, sub):
        data = self.call('GET', '/users/' + uid(sub) + '/groups?max=1000')
        check(len(data) < 1000, 'identity')
        result = {r['path']: r['id'] for r in data}
        for role, group in GROUP.items():
            if group in result:
                check(result[group] == self.config[role], 'identity')
        return set(result)

    def check(self, sub, name, role, *, closing=False):
        person = self.call('GET', '/users/' + uid(sub))
        check(
            USER.fullmatch(name)
            and person['username'] == name
            and person['id'] == sub
            and (person['enabled'] or closing)
            and not person.get('serviceAccountClientId')
            and person.get('emailVerified')
            and person.get('email', '').endswith(admission.DOMAIN),
            'identity',
        )
        roles = self.groups(sub)
        if role == 'student':
            check(roles == {GROUP[role]}, 'permission')
        else:
            check(GROUP[role] in roles and GROUP['student'] not in roles, 'advisor')
        return person

    def disable(self, job):
        person = self.check(job.sub, job.user, 'student', closing=True)
        path = '/users/' + job.sub
        if person['enabled']:
            self.call('PUT', path, {'enabled': False})
        self.call('POST', path + '/logout')
        check(
            not self.check(job.sub, job.user, 'student', closing=True)['enabled']
            and self.call('GET', path + '/sessions') == [],
            'identity',
            retry=True,
        )


def links():
    """The provider subject is not returned by Coder's public user API.
    Read only its existing OIDC join. Never select tokens, hashes or claims.
    """
    query = b"""BEGIN READ ONLY;
    SELECT json_build_object('link',l.linked_id,'user',u.id,'name',u.username,
        'privileged',cardinality(u.rbac_roles)>0 OR u.is_system OR u.is_service_account)
      FROM user_links l JOIN users u ON l.user_id=u.id
     WHERE l.login_type='oidc' AND u.login_type='oidc' AND NOT u.deleted;
    COMMIT;"""
    rows = kube(
        '-n',
        'lab-candidate-r8',
        'exec',
        '-i',
        'postgres-0',
        '--',
        'sh',
        '-c',
        'exec psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d coder_candidate_r8',
        data=query,
    )
    people = {}
    for row in rows.splitlines():
        record = json.loads(row)
        prefix = ISSUER + '||'
        check(record['link'].startswith(prefix), 'identity')
        sub = uid(record['link'][len(prefix) :])
        check(sub not in people, 'identity')
        people[sub] = (uid(record['user']), record['name'], record['privileged'])
    return people


def lookup(job, *, closing=False):
    """Do not miss a user who visited only Coder and never entered the portal."""
    ids = links()
    if not job.owner and job.sub not in ids:
        check(all(name != job.user for _, name, _ in ids.values()), 'identity')
        return None
    check(job.sub in ids, 'identity')
    owner, name, privileged = ids[job.sub]
    check(
        not privileged
        and name == job.user
        and owner != job.actor
        and (not job.owner or job.owner == owner),
        'identity',
    )
    person = admission.coder_read('users/' + owner)
    check(
        person['login_type'] == 'oidc'
        and person['username'] == name
        and not person['roles']
        and person['id'] == owner
        and (closing or person['status'] == 'active'),
        'identity',
    )
    return owner


def namespace(owner, *, optional=False):
    name = 'coder-u-' + uid(owner)
    space = get('namespace', name, optional=optional)
    if space is not None:
        labels = space['metadata']['labels']
        check(
            labels[LAB + 'owner-id'] == owner
            and labels[LAB + 'managed-by'] == 'lab-runtime'
            and not space['metadata'].get('deletionTimestamp'),
            'identity',
        )
    return space


def idle(job, owner):
    """Graduation never stops a workspace or cancels a training job."""
    check(not job.task['busy'], 'running')
    if not owner:
        return
    work = admission.coder_read('workspaces?limit=1000&q=owner%3A' + job.user)
    check(
        len(work['workspaces']) == work['count']
        and all(item['owner_id'] == owner for item in work['workspaces']),
        'workspace',
    )
    check(
        all(item['latest_build']['status'] in ('stopped', 'deleted') for item in work['workspaces']),
        'running',
    )
    space = namespace(owner, optional=True)
    if space is None:
        return
    ns = 'coder-u-' + owner
    running = [
        p for p in get('pods', ns=ns)['items'] if p['status']['phase'] not in ('Succeeded', 'Failed')
    ]
    for pod in running:
        labels = pod['metadata']['labels']
        annotations = space['metadata'].get('annotations', {})
        sid = annotations.get(LAB + 'exchange-storage-id')
        project = job.task.get('project_view')
        if project and labels.get(LAB + 'storage-id') == project['id']:
            from student_projects import ProjectService
            dav = ProjectService.from_job(job, project).matches_pod(pod)
        else:
            dav = sid and labels.get('app') == 'lab-exchange-dav' and labels.get(LAB + 'storage-id') == sid
        grace = (
            labels.get(LAB + 'home-grace') == 'true'
            and labels.get(LAB + 'owner-id') == owner
            and labels.get(LAB + 'managed-by') == 'lab-runtime'
        )
        check(dav or grace, 'running')
    for batch in get('jobs', ns=ns)['items']:
        check(
            any(
                c['status'] == 'True' and c['type'] in ('Complete', 'Failed')
                for c in batch.get('status', {}).get('conditions', [])
            ),
            'running',
        )


def suspend(job, owner):
    """Reuse the same short-lived maintenance API as Coder operations.
    No long-lived write credential is installed in Policy or the operator.
    """
    check(job.task.get('retirement') == 'retiring' and lookup(job, closing=True) == owner, 'identity')
    if not owner:
        return
    path = 'users/' + uid(owner)
    if admission.coder_read(path)['status'] == 'suspended':
        return
    service = 'http://' + service_ip('coder', admission.CODER) + ':3000/api/v2/'
    sys.path.insert(0, str(ROOT / 'deploy/coder-candidate/platform/cpu-pilot'))
    import trial_support

    # Use the installed maintenance code and the original private operator
    # state. There is never a copy of Coder credentials in a release package.
    trial_support.ROOT = CONTROL
    with requests.Session() as session:
        session.trust_env = False
        info = session.get(service + 'buildinfo', timeout=10, allow_redirects=False)
        check(info.status_code == 200 and info.json()['version'] == 'v2.38.7+2a7bf82', 'verification')
        with trial_support.maintenance(STATE) as token:
            idle(job, owner)
            check(lookup(job, closing=True) == owner, 'identity')
            r = session.put(
                service + path + '/status/suspend',
                json={},
                headers={'Coder-Session-Token': token},
                timeout=15,
                allow_redirects=False,
            )
            check(
                r.status_code == 200 and r.json()['id'] == owner and r.json()['status'] == 'suspended',
                'permission',
            )
    check(not (STATE / 'evidence/maintenance-logout-failed.json').exists(), 'credentials')
    check(admission.coder_read(path)['status'] == 'suspended', 'identity')
