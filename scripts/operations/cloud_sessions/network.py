"""Only the two current server workloads may use this internal notification path."""

import json
from dataclasses import dataclass

from keycloak_admin import NAMESPACE as IDP
from release_bundle import k, require

CLOUD = 'lab-cloud'
NAME = 'lab-cloud-backchannel'
LABELS = {'app.kubernetes.io/managed-by': 'lab-cloud-sessions'}
IDP_LABEL = {'app.kubernetes.io/name': 'keycloak'}
CLOUD_LABEL = {'app': 'nextcloud'}
INSTANCE = {**CLOUD_LABEL, 'statefulset.kubernetes.io/pod-name': 'cloud-0'}
PORT = {'protocol': 'TCP', 'port': 8080}
NODE = 'lab-control-02'


def get(namespace, *args):
    result = k('--request-timeout=10s', '-n', namespace, 'get', *args, '-o', 'json')
    return json.loads(result) if result else None


def check_servers():
    """Do not make the first policy in either direction or target a moved service."""
    identities = []
    for ns, workload, role, label, direction in (
        (IDP, 'deployment/keycloak', 'keycloak', IDP_LABEL, 'Egress'),
        (CLOUD, 'statefulset/cloud', 'cloud-live', CLOUD_LABEL, 'Ingress'),
    ):
        spec = get(ns, 'networkpolicy', role)['spec']
        require(
            spec['podSelector'] == {'matchLabels': label} and direction in spec['policyTypes'],
            'missing baseline network isolation',
        )
        template = get(ns, workload)['spec']['template']
        require(
            template['spec']['nodeSelector']['kubernetes.io/hostname'] == NODE,
            'internal session path requires both servers on 02',
        )
        selector = ','.join(f'{key}={value}' for key, value in label.items())
        (pod,) = get(ns, 'pods', '-l', selector)['items']
        require(
            pod['spec']['nodeName'] == NODE
            and not pod['metadata'].get('deletionTimestamp')
            and any(c['type'] == 'Ready' and c['status'] == 'True' for c in pod['status']['conditions']),
            'expected one ready server on 02',
        )
        identities.append(pod['metadata']['uid'])
    service = get(CLOUD, 'service', 'cloud')
    spec = service['spec']
    require(
        spec['type'] == 'ClusterIP'
        and not spec.get('externalIPs')
        and spec['selector'] == CLOUD_LABEL
        and spec['ports'] == [{**PORT, 'targetPort': 8080}],
        'unexpected Cloud service',
    )
    (slice_,) = get(CLOUD, 'endpointslices', '-l', 'kubernetes.io/service-name=cloud')['items']
    (endpoint,) = slice_['endpoints']
    ref = endpoint['targetRef']
    require(
        endpoint['conditions']['ready']
        and ref['uid'] == identities[-1]
        and ref['kind'] == 'Pod'
        and ref['namespace'] == CLOUD
        and ref['name'] == 'cloud-0',
        'unexpected Cloud target',
    )
    return (*identities, service['metadata']['uid'])


def peer(ns, labels):
    return dict(
        namespaceSelector={'matchLabels': {'kubernetes.io/metadata.name': ns}},
        podSelector={'matchLabels': labels},
    )


def rules():
    return (
        Policy(CLOUD, INSTANCE, 'Ingress', {'from': [peer(IDP, IDP_LABEL)]}),
        Policy(IDP, IDP_LABEL, 'Egress', {'to': [peer(CLOUD, INSTANCE)]}),
    )


@dataclass
class Policy:
    namespace: str
    selector: dict
    direction: str
    peers: dict

    @property
    def name(self):
        return self.namespace + '/' + NAME

    def document(self):
        spec = {
            'podSelector': {'matchLabels': self.selector},
            'policyTypes': [self.direction],
            self.direction.lower(): [{**self.peers, 'ports': [PORT]}],
        }
        return dict(
            apiVersion='networking.k8s.io/v1',
            kind='NetworkPolicy',
            metadata=dict(namespace=self.namespace, name=NAME, labels=LABELS),
            spec=spec,
        )

    def checked(self, obj):
        meta = obj['metadata']
        require(
            meta['name'] == NAME
            and meta['namespace'] == self.namespace
            and meta.get('labels') == LABELS
            and obj['spec'] == self.document()['spec']
            and not any(meta.get(key) for key in ('deletionTimestamp', 'ownerReferences', 'finalizers')),
            'unexpected network policy for ' + self.name,
        )
        return meta

    def lookup(self):
        obj = get(self.namespace, 'networkpolicy', NAME, '--ignore-not-found')
        return self.checked(obj) if obj else None

    def current(self):
        return self.lookup() is not None

    def install(self, *, dry=False):
        created = k(
            'create',
            '--request-timeout=10s',
            '--dry-run=' + ('server' if dry else 'none'),
            '-o',
            'json',
            '-f',
            '-',
            obj=self.document(),
        )
        self.checked(json.loads(created))

    def remove(self):
        meta = self.lookup()
        if meta is None:
            return
        preconditions = {key: meta[key] for key in ('uid', 'resourceVersion')}
        path = f'/apis/networking.k8s.io/v1/namespaces/{self.namespace}/networkpolicies/{NAME}'
        options = dict(apiVersion='v1', kind='DeleteOptions', preconditions=preconditions)
        result = json.loads(
            k('delete', '--raw=' + path, '--filename=-', '--request-timeout=10s', obj=options)
        )
        require(
            result.get('status') == 'Success'
            and result['details']['name'] == NAME
            and result['details']['uid'] == preconditions['uid'],
            'unexpected policy removal',
        )
