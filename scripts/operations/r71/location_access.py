"""Grant the existing Runtime one read-only Longhorn collection.

The account already reads PVs, PVCs and Volumes. A namespaced Role keeps
replica metadata out of its ClusterRole. Never adopt a similarly named grant,
modify an existing rule, or attach the role to another account.
"""

import json

NAMESPACE = 'longhorn-system'
NAME = 'lab-runtime-home-locations'
GROUP = 'rbac.authorization.k8s.io'
RUNTIME = 'lab-runtime'
ACCOUNT_NAMESPACE = 'lab-runtime-system'


def manifests():
    metadata = dict(name=NAME, namespace=NAMESPACE, labels={'app.kubernetes.io/managed-by': 'lab-runtime-release'})
    base = dict(apiVersion=GROUP + '/v1', metadata=metadata)
    return (
        dict(base, kind='Role', rules=[dict(apiGroups=['longhorn.io'], resources=['replicas'], verbs=['list'])]),
        dict(base, kind='RoleBinding', roleRef=dict(apiGroup=GROUP, kind='Role', name=NAME),
             subjects=[dict(kind='ServiceAccount', namespace=ACCOUNT_NAMESPACE, name=RUNTIME)]),
    )


def verify(expected, current):
    meta = current['metadata']
    if (meta.get('deletionTimestamp') or meta.get('ownerReferences') or meta.get('finalizers')
            or any(meta.get(k) != v for k, v in expected['metadata'].items())
            or {k: v for k, v in current.items() if k != 'metadata'}
            != {k: v for k, v in expected.items() if k != 'metadata'}):
        raise ValueError('unexpected Home location ' + expected['kind'])


def ensure(k, action, namespace, template):
    if namespace != ACCOUNT_NAMESPACE or template['spec'].get('serviceAccountName') != RUNTIME:
        raise ValueError('unexpected Home observer service account')
    if action not in ('check', 'stage', 'release', 'verify'):
        raise ValueError('unknown release action')
    # A RoleBinding may predate a Role. Creating that Role must not silently
    # grant some other service account access to replica locations.
    flags = ('-n', NAMESPACE, '--request-timeout=8s', '-o', 'json')
    bindings = json.loads(k('get', 'rolebindings', *flags))
    if bindings['metadata'].get('continue') or not isinstance(bindings['items'], list):
        raise ValueError('incomplete Longhorn role binding inventory')
    role, binding = manifests()
    for item in bindings['items']:
        if item['roleRef'] == binding['roleRef'] or item['metadata']['name'] == NAME:
            verify(binding, item)

    for expected in (role, binding):
        query = ('get', expected['kind'].lower(), NAME, '--ignore-not-found', *flags)
        raw = k(*query)
        if raw:
            verify(expected, json.loads(raw))
            continue
        if action not in ('check', 'stage'):
            raise ValueError('stage the Home location role before releasing Runtime')
        create = ('create', '-f', '-', *flags)
        verify(expected, json.loads(k(*create, '--dry-run=server', obj=expected)))
        if action == 'stage':
            verify(expected, json.loads(k(*create, obj=expected)))
            verify(expected, json.loads(k(*query)))
    print('PASS Home replica list only in longhorn-system', action, flush=True)
