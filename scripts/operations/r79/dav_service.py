"""Narrow cluster interface for DAV rotation. Never access the auth Secret or workspace."""

import base64
import json
import re
import time

from student_control import LAB, OPS, ROOT, check, get, kube, uid
from student_cloud import CLOUD, idle
from student_objects import delete_checked
from dav_rotation import dav

LAYOUT = ROOT / 'services/lab-runtime/internal/davrelease/projects.json'
IMAGE = json.loads(LAYOUT.read_bytes())['pod']['containers'][0]['image']


def selector(endpoint):
    return {'app': 'lab-exchange-dav', LAB + 'storage-id': endpoint.sid}


def secret_name(endpoint):
    return 'exchange-dav-tls-' + endpoint.sid


def live_metadata(resource, endpoint, name):
    meta = resource['metadata']
    check(
        meta['name'] == name
        and meta['namespace'] == endpoint.namespace
        and not meta.get('deletionTimestamp')
        and uid(meta['uid']),
        'changed',
    )
    return meta


def check_template(endpoint, spec, labels):
    required = {**selector(endpoint), LAB + 'exchange-generation': endpoint.generation}
    (container,) = spec['containers']
    (tls,) = [part for part in spec['volumes'] if part['name'] == 'tls']
    check(
        all(labels.get(k) == v for k, v in required.items())
        and container['name'] == 'dav'
        and container['image'] == IMAGE
        and tls['secret']['secretName'] == secret_name(endpoint)
        and not spec.get('ephemeralContainers'),
        'changed',
    )


def authority(endpoint, old, desired):
    code = (OPS / 'dav_authority.php').read_text().removeprefix('<?php')
    data = [endpoint.host, endpoint.projects_only, old['ca.pem'], desired['ca.pem']]
    check(kube(*CLOUD, code, data=json.dumps(data).encode()) == b'ok', 'trust')


def tls_data(parts):
    return {name: base64.b64encode(parts[name].encode()).decode() for name in ('tls.key', 'tls.crt')}


def identity(endpoint, parts, labels):
    return dict(
        apiVersion='v1',
        kind='Secret',
        immutable=True,
        type='Opaque',
        metadata=dict(name=secret_name(endpoint), namespace=endpoint.namespace, labels=labels),
        data=tls_data(parts),
    )


def current(endpoint, *, optional=False):
    name = secret_name(endpoint)
    value = get('secret', name, endpoint.namespace, optional=optional)
    if value is None:
        check(optional)
        return None
    meta = live_metadata(value, endpoint, name)
    labels = meta.get('labels', {})
    check(
        value['immutable'] is True
        and value['type'] == 'Opaque'
        and not any(meta.get(k) for k in ('annotations', 'finalizers', 'ownerReferences'))
        and (not labels or all(labels.get(k) == v for k, v in selector(endpoint).items())),
        'changed',
    )
    return value


class Service:
    def __init__(self, cluster):
        self.cluster = cluster

    def fingerprint(self, endpoint):
        (pin,) = dav.connections(self.cluster, [endpoint])
        return pin

    def binding(self, endpoint):
        check(endpoint in dav.active_endpoints(self.cluster), 'changed')
        service, deployment = (
            get(kind, endpoint.name, endpoint.namespace) for kind in ('svc', 'deployment')
        )
        svc, dep = (live_metadata(item, endpoint, endpoint.name) for item in (service, deployment))
        spec = deployment['spec']
        template = spec['template']
        check_template(endpoint, template['spec'], template['metadata']['labels'])
        check(
            service['spec']['selector'] == selector(endpoint)
            and spec['selector'] == {'matchLabels': selector(endpoint)}
            and spec['strategy']['type'] == 'Recreate'
            and spec['replicas'] == 1
            and deployment['status']['observedGeneration'] == dep['generation'],
            'changed',
        )
        return dict(
            service=svc['uid'],
            deployment=dep['uid'],
            revision=dep['generation'],
            address=service['spec']['clusterIP'],
        )

    def ready(self, endpoint, binding):
        """Accept only the live controller chain and one ready, idle DAV endpoint."""
        check(self.binding(endpoint) == binding, 'changed')
        pods = get(
            'pods',
            ns=endpoint.namespace,
            selector='app=lab-exchange-dav,' + LAB + 'storage-id=' + endpoint.sid,
        )['items']
        check(len(pods) == 1, 'unavailable')
        (pod,) = pods
        meta, status = pod['metadata'], pod['status']
        check_template(endpoint, pod['spec'], meta['labels'])
        (rs,) = meta['ownerReferences']
        check(
            rs['kind'] == 'ReplicaSet'
            and rs['controller'] is True
            and re.fullmatch(endpoint.name + '-[a-z0-9]{5,12}', rs['name'])
            and re.fullmatch(rs['name'] + '-[a-z0-9]{5}', meta['name']),
            'changed',
        )
        live_metadata(pod, endpoint, meta['name'])
        parent = live_metadata(get('rs', rs['name'], endpoint.namespace), endpoint, rs['name'])
        (dep,) = parent['ownerReferences']
        check(
            uid(rs['uid']) == parent['uid']
            and dep['uid'] == binding['deployment']
            and dep['kind'] == 'Deployment'
            and dep['controller'] is True
            and dep['name'] == endpoint.name,
            'changed',
        )
        check(
            any(c['type'] == 'Ready' and c['status'] == 'True' for c in status['conditions']), 'unavailable'
        )
        idle([binding['address'], status['podIP']], kube)
        return meta

    def preflight(self, endpoint, old, pin):
        binding = self.binding(endpoint)
        self.ready(endpoint, binding)
        check(self.fingerprint(endpoint) == pin, 'trust')
        authority(endpoint, old, old)
        secret = current(endpoint)
        check(secret['data'] == tls_data(old), 'credentials')
        return dict(service=binding, labels=secret['metadata'].get('labels', {}))

    def switch(self, endpoint, record, old, desired, pin):
        binding, labels = record['service'], record['labels']
        check(binding == self.binding(endpoint), 'changed')
        secret = current(endpoint, optional=True)
        wanted = identity(endpoint, desired, labels)
        if secret:
            check(secret['metadata'].get('labels', {}) == labels, 'changed')
            if secret['data'] != wanted['data']:
                check(secret['data'] == tls_data(old), 'changed')
                self.ready(endpoint, binding)
                delete_checked(secret['metadata'], 'api/v1', 'secrets')
                secret = None
        if not secret:
            kube('create', '-f', '-', data=json.dumps(wanted).encode())
        final = current(endpoint)
        check(final['data'] == wanted['data'] and final['metadata'].get('labels', {}) == labels, 'changed')

        # An interruption may leave either a healthy old Pod or no Pod while
        # Kubernetes remounts the Secret. Let the controller settle first.
        self.wait(endpoint)
        self.ready(endpoint, binding)
        authority(endpoint, old, desired)
        if self.fingerprint(endpoint) != pin:
            # The old process loads the key only at startup. Withdrawing old
            # trust prevents new Cloud requests. Check for active transfers again.
            meta = self.ready(endpoint, binding)
            delete_checked(meta, 'api/v1', 'pods')
            self.wait(endpoint)
            for _ in range(25):
                if self.fingerprint(endpoint) == pin:
                    break
                time.sleep(1)
        check(self.binding(endpoint) == binding and self.fingerprint(endpoint) == pin, 'trust')

    @staticmethod
    def wait(endpoint):
        kube(
            '-n',
            endpoint.namespace,
            'rollout',
            'status',
            'deployment/' + endpoint.name,
            '--timeout=95s',
            timeout=105,
        )
