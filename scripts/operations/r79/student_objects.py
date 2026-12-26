"""Small, owner-scoped Kubernetes operations used by student delivery."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import time

import yaml

from student_control import LAB, ROOT, STORAGE, check, get, kube, uid

RESOURCE = {
    'Deployment': ('apis/apps/v1', 'deployments'),
    'Secret': ('api/v1', 'secrets'),
    'Service': ('api/v1', 'services'),
    'NetworkPolicy': ('apis/networking.k8s.io/v1', 'networkpolicies'),
    'RoleBinding': ('apis/rbac.authorization.k8s.io/v1', 'rolebindings'),
    'Role': ('apis/rbac.authorization.k8s.io/v1', 'roles'),
}


def delete_checked(meta, group, resource, actor=()):
    ns, name = meta['namespace'], meta['name']
    path = f'/{group}/namespaces/{ns}/{resource}/{name}'
    body = dict(
        kind='DeleteOptions',
        apiVersion='v1',
        propagationPolicy='Background',
        preconditions=dict(uid=uid(meta['uid']), resourceVersion=meta['resourceVersion']),
    )
    kube(*actor, 'delete', '--raw=' + path, '-f', '-', data=json.dumps(body).encode())


def verify(live, wanted):
    kind = wanted['kind']
    meta, target = live['metadata'], wanted['metadata']
    check(
        kind in RESOURCE
        and live['kind'] == kind
        and live['apiVersion'] == wanted['apiVersion']
        and not meta.get('deletionTimestamp')
        and all(meta[k] == target[k] for k in ('name', 'namespace'))
        and all(meta.get('labels', {}).get(k) == v for k, v in target.get('labels', {}).items())
        and all(meta.get('annotations', {}).get(k) == v for k, v in target.get('annotations', {}).items()),
        'changed',
    )
    if kind == 'Deployment':
        actual, expected = live['spec'], wanted['spec']
        check(
            all(actual[k] == expected[k] for k in ('replicas', 'strategy', 'selector'))
            and actual['template']['spec'] == expected['template']['spec']
            and actual['template']['metadata']['labels'] == expected['template']['metadata']['labels'],
            'changed',
        )
    elif kind == 'Service':
        actual, expected = live['spec'], wanted['spec']
        check(
            not actual.get('externalIPs')
            and not actual.get('externalName')
            and all(actual[k] == v for k, v in expected.items()),
            'changed',
        )
    elif kind == 'NetworkPolicy':
        # Kubernetes drops empty egress arrays on readback.
        actual = dict(live['spec'])
        actual.setdefault('egress', [])
        check(actual == wanted['spec'], 'changed')
    else:
        check(all(live.get(k) == v for k, v in wanted.items() if k != 'metadata'), 'changed')
    uid(meta['uid'])


@dataclass(frozen=True)
class Delivery:
    owner: str
    sid: str

    def __post_init__(self):
        uid(self.owner)
        check(STORAGE.fullmatch(self.sid), 'identity')

    @property
    def ns(self):
        return 'coder-u-' + self.owner

    @property
    def name(self):
        return 'exchange-dav-' + self.sid

    def target(self, wanted):
        meta = wanted['metadata']
        kind = wanted['kind']
        names = {
            'Deployment': [self.name],
            'Service': [self.name],
            'Secret': ['exchange-dav-' + k + '-' + self.sid for k in ('auth', 'tls')],
            'Role': ['project-publisher-' + self.sid],
            'RoleBinding': ['project-publisher-' + self.sid],
            'NetworkPolicy': ['exchange-dav-allow-cloud-' + self.sid, 'exchange-dav-allow-' + self.sid],
        }
        check(kind in names and meta['name'] in names[kind], 'identity')
        cloud = kind == 'NetworkPolicy' and meta['name'] == 'exchange-dav-allow-' + self.sid
        check(meta['namespace'] == ('lab-cloud' if cloud else self.ns), 'identity')
        return kind, meta['name'], meta['namespace']

    def find(self, wanted):
        live = get(*self.target(wanted), optional=True)
        if live:
            verify(live, wanted)
        return live

    def ensure(self, wanted, actor=()):
        found = self.find(wanted)
        if not found:
            args = [*actor, 'create', '-f', '-']
            data = json.dumps(wanted).encode()
            if wanted['kind'] == 'Deployment':
                check(actor, 'permission')
                kube(*args, '--dry-run=server', data=data)
            kube(*args, data=data)
            found = self.find(wanted)
        check(found, 'mount', retry=True)
        return found

    def remove(self, wanted, *, actor=(), expected_uid=None):
        kind, name, ns = self.target(wanted)
        item = self.find(wanted)
        if not item:
            return
        check(kind != 'Deployment' or actor, 'permission')
        meta = item['metadata']
        check(not expected_uid or meta['uid'] == expected_uid, 'changed')
        group, resource = RESOURCE[kind]
        delete_checked(meta, group, resource, actor)

    def roles(self):
        # Separate names avoid changing the role of a retained experiment disk.
        source = ROOT / 'deploy/lab-runtime/r50-exchange-pilot/rbac.yaml'
        body = source.read_text().replace('coder-u-00000000-0000-4000-8000-000000000001', self.ns)
        role, grant = list(yaml.safe_load_all(body.replace('1' * 32, self.sid)))[2:]
        for obj in (role, grant):
            obj['metadata'].update(
                name='project-publisher-' + self.sid, labels={LAB + 'project-view-id': self.sid}
            )
        grant['roleRef']['name'] = role['metadata']['name']
        check(
            grant['subjects']
            == [dict(kind='ServiceAccount', name='exchange-dav', namespace='lab-publisher')]
            and role['rules'][1]['resourceNames'] == [self.name],
            'permission',
        )
        return role, grant

    def clear_publisher(self):
        role, grant = self.roles()
        self.remove(grant)
        self.remove(role)

    @contextmanager
    def publisher(self):
        role, grant = self.roles()
        # Resume only a verified, unfinished grant for this exact service.
        role_id = self.ensure(role)['metadata']['uid']
        try:
            grant_id = self.ensure(grant)['metadata']['uid']
            try:
                time.sleep(1)
                yield ('--as', 'system:serviceaccount:lab-publisher:exchange-dav', '-n', self.ns)
            finally:
                self.remove(grant, expected_uid=grant_id)
        finally:
            self.remove(role, expected_uid=role_id)
