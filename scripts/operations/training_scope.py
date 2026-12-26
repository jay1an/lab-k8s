"""Install verified training resources. Workspaces and students get no Kubernetes permissions."""

import hashlib
import json
from uuid import UUID
from pathlib import Path

from release_bundle import k, require

CA_PATH = Path('deploy/platform/python-index/issuer.crt')
CA = Path(__file__).resolve().parents[2] / CA_PATH
CA_SHA = '83e417b355d42d7ab48d6cc33582bf7ba2af0b65ec3ac2fc73d313188cce80d4'

TAG = 'lab-training-r58'
RBAC = 'rbac.authorization.k8s.io/v1'


def owner_namespace(user):
    identity = UUID(user)
    require(identity.int and str(identity) == user, 'expected a canonical Coder owner ID')
    return 'coder-u-' + user


def objects(user):
    # Ordered so a partially installed namespace cannot dispatch a task.
    # The only grant comes last and belongs to Runtime.
    ns = owner_namespace(user)

    def item(api, kind, name, namespace=None, **fields):
        meta = dict(
            name=name,
            labels={'app.kubernetes.io/managed-by': 'lab-training', 'lab.example/component': 'training'},
        )
        if namespace:
            meta['namespace'] = namespace
        return dict(apiVersion=api, kind=kind, metadata=meta, **fields)

    ca = CA.read_bytes()
    require(
        hashlib.sha256(ca).hexdigest() == CA_SHA
        and ca.count(b'BEGIN CERTIFICATE') == 1
        and b'PRIVATE' not in ca,
        'package CA changed',
    )
    yield item(
        'scheduling.k8s.io/v1',
        'PriorityClass',
        'lab-batch',
        globalDefault=False,
        value=-10,
        preemptionPolicy='Never',
    )
    yield item(
        'v1',
        'ConfigMap',
        'lab-training-index-83e417b355d4',
        ns,
        immutable=True,
        data={'ca.crt': ca.decode()},
    )
    tasks = {
        'app': 'lab-training',
        'lab.example/managed-by': 'lab-runtime',
        'lab.example/owner-id': user,
        'lab.example/training-phase': 'prepare',
    }

    def peer(name, pods):
        return dict(
            namespaceSelector=dict(matchLabels={'kubernetes.io/metadata.name': name}),
            podSelector=dict(matchLabels=pods),
        )

    ports = [dict(protocol='TCP', port=8443)]
    index = {'app': 'lab-python-index'}
    yield item(
        'networking.k8s.io/v1',
        'NetworkPolicy',
        TAG,
        ns,
        spec=dict(
            podSelector=dict(matchLabels=tasks),
            policyTypes=['Egress'],
            egress=[
                dict(
                    to=[peer('kube-system', {'k8s-app': 'kube-dns'})],
                    ports=[dict(protocol=t, port=53) for t in ('UDP', 'TCP')],
                ),
                dict(to=[peer('lab-python-index', index)], ports=ports),
            ],
        ),
    )
    yield item(
        'networking.k8s.io/v1',
        'NetworkPolicy',
        TAG + '-' + user,
        'lab-python-index',
        spec=dict(
            podSelector=dict(matchLabels=index),
            policyTypes=['Ingress'],
            ingress=[{'from': [peer(ns, tasks)], 'ports': ports}],
        ),
    )
    yield item(
        RBAC,
        'Role',
        TAG,
        ns,
        rules=[
            dict(apiGroups=['batch'], resources=['jobs'], verbs=['create', 'patch', 'delete']),
            dict(apiGroups=[''], resources=['pods/log'], verbs=['get']),
        ],
    )
    yield item(
        RBAC,
        'RoleBinding',
        TAG,
        ns,
        roleRef=dict(apiGroup='rbac.authorization.k8s.io', kind='Role', name=TAG),
        subjects=[dict(kind='ServiceAccount', name='lab-runtime', namespace='lab-runtime-system')],
    )


def install(user, dry, verify=False, *, report=None):
    ns = owner_namespace(user)
    labels = json.loads(k('get', 'namespace', ns, '-o', 'json'))['metadata']['labels']
    require(
        labels['lab.example/owner-id'] == user
        and labels['lab.example/managed-by'] == 'lab-runtime'
        and labels.get('lab.example/suspended') != 'true'
        and labels['pod-security.kubernetes.io/enforce'] == 'restricted',
        'scope changed',
    )
    deny = json.loads(k('-n', ns, 'get', 'netpol', 'lab-runtime-default-deny', '-o', 'json'))['spec']
    require(
        not deny['podSelector']
        and set(deny['policyTypes']) == {'Ingress', 'Egress'}
        and not deny.get('ingress')
        and not deny.get('egress'),
        'network isolation missing',
    )
    for item in objects(user):
        meta = item['metadata']
        scope = ['-n', meta['namespace']] if 'namespace' in meta else []
        current = k(*scope, 'get', item['kind'], meta['name'], '--ignore-not-found', '-o', 'json')
        if not current:
            require(not verify, 'missing ' + item['kind'])
            current = k(
                'create', '--dry-run=' + ('server' if dry else 'none'), '-f', '-', '-o', 'json', obj=item
            )
        got = json.loads(current)
        if item['kind'] == 'PriorityClass':
            got.setdefault('globalDefault', False)
        require(
            not got['metadata'].get('deletionTimestamp')
            and all(got.get(key) == value for key, value in item.items() if key != 'metadata')
            and all(got['metadata'][key] == value for key, value in meta.items()),
            'object drift ' + item['kind'],
        )
        if report:
            report(item['kind'], meta['name'], 'dry run' if dry else 'enrolled')
