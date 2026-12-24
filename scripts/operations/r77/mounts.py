"""Only the new Policy binary receives the member-directory credential."""
import copy

ACCOUNT = 'lab-member-provisioner'
ENV = 'LAB_POLICY_MEMBER_DIRECTORY'
ROOT = '/etc/lab-members'
MOUNT = dict(name=ACCOUNT, readOnly=True, mountPath=ROOT)
VOLUME = dict(name=ACCOUNT, secret=dict(secretName=ACCOUNT, defaultMode=0o440))
SETTING = dict(name=ENV, value=ROOT)
LABELS = {'app.kubernetes.io/managed-by': 'lab-member-release'}


def member_mount(template, enabled, *, change=False):
    spec = template['spec']
    container, = spec['containers']
    if any(v['name'] == 'LAB_POLICY_MEMBER_TEST_ORIGIN' for v in container['env']):
        raise ValueError('test origin forbidden on cluster')
    for values, entry in ((spec['volumes'], VOLUME), (container['volumeMounts'], MOUNT), (container['env'], SETTING)):
        if change:
            if enabled:
                values.append(copy.deepcopy(entry))
            else:
                values.remove(entry)
        found = [item for item in values if item['name'] == entry['name'] or item.get('mountPath') == ROOT
                 or item.get('secret',{}).get('secretName') == ACCOUNT]
        if found != ([entry] if enabled else []):
            raise ValueError('member credential mount drift')
    for init in spec.get('initContainers', []):
        if any(v['name']==ACCOUNT for v in init.get('volumeMounts', [])):
            raise ValueError('credential on init container')


def network():
    """Exact workload selectors in both directions, one internal port only."""
    def rule(local, remote, flow, side):
        def labels(pair):
            return {'app.kubernetes.io/name': pair[1]}
        peer = dict(namespaceSelector=dict(matchLabels={'kubernetes.io/metadata.name': remote[0]}),
                    podSelector=dict(matchLabels=labels(remote)))
        permission = {side: [peer], 'ports': [dict(port=8080, protocol='TCP')]}
        spec = dict(podSelector=dict(matchLabels=labels(local)), policyTypes=[flow])
        spec[flow.lower()] = [permission]
        return dict(apiVersion='networking.k8s.io/v1', kind='NetworkPolicy',
                    metadata=dict(name=ACCOUNT, namespace=local[0], labels=LABELS), spec=spec)

    origin = ('lab-policy', 'lab-policy')
    target = ('lab-idp-candidate', 'keycloak')
    return [rule(origin, target, 'Egress', 'to'), rule(target, origin, 'Ingress', 'from')]
