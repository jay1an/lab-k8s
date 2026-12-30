"""Small Kubernetes client for the control-02 maintenance commands.

Only fixed operation names escape on failure. Never print a kubectl response,
a SQL error or the contents of the restored application configuration.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

OPS = Path(__file__).resolve().parents[1]
ROOT = OPS.parents[1]
CONTEXT = 'kubernetes-admin@lab-gpu-cloud'
NODE = 'lab-control-02'
ADDRESS = '192.168.1.206'
RESERVED = 'lab.example/reserved'
DB_NS = 'lab-candidate-r8'
CLOUD_NS = 'lab-cloud'
OWNER = 'lab.example/isolated-recovery'
BASE = ['/usr/bin/kubectl', '--context', CONTEXT]


class GuardError(RuntimeError):
    """Operator-safe diagnostic. No user content or command output."""


def require(ok, diagnostic):
    if not ok:
        raise GuardError(diagnostic)


def run(*args, data=None, timeout=35):
    if isinstance(data, (dict, list)):
        data = json.dumps(data).encode()
    try:
        stdin = {'stdin': data} if hasattr(data, 'fileno') else {'input': data}
        result = subprocess.run([*BASE, *args], capture_output=True, timeout=timeout, **stdin)
    except subprocess.TimeoutExpired:
        raise GuardError('Kubernetes operation timed out') from None
    require(result.returncode == 0, 'Kubernetes operation failed')
    return result.stdout


def get(ns, kind, *args):
    scope = ['-n', ns] if ns else []
    return json.loads(run('get', kind, *args, *scope, '-o', 'json', '--request-timeout=15s'))


def execute(ns, name, container, *cmd, data=None, timeout=35):
    return run('exec', '-n', ns, name, '-c', container, *(['-i'] if data is not None else []),
               '--', *cmd, data=data, timeout=timeout)


def wait_for(check, reason, seconds, interval=1):
    deadline = time.monotonic() + seconds
    while True:
        result = check()
        if result:
            return result
        require(time.monotonic() < deadline, reason)
        time.sleep(interval)


def context():
    require(os.uname().nodename == 'lab-control-01', 'run from lab-control-01')
    require(subprocess.check_output(['/usr/bin/kubectl', 'config', 'current-context'],
                                    timeout=10).decode().strip() == CONTEXT, 'wrong context')
    node = get(None, 'node', NODE)
    require(node['spec'].get('unschedulable') and
            {'type': 'InternalIP', 'address': ADDRESS} in node['status']['addresses']
            and any(t.get('key') == RESERVED and t.get('value') == 'pending' and t['effect'] == 'NoSchedule'
                    for t in node['spec'].get('taints', [])), '02 identity or reservation changed')
    conditions = {c['type']: c['status'] for c in node['status']['conditions']}
    require(conditions.get('Ready') == 'True' and
            all(conditions.get(k) == 'False' for k in ('MemoryPressure', 'DiskPressure', 'PIDPressure')),
            '02 unavailable or under pressure')


def check_headroom(*, cloud):
    """Do not crowd out 02 or use a swapped local disk while staging a restore."""
    node = get(None, 'node', NODE)
    metrics = json.loads(run('get', '--raw=/apis/metrics.k8s.io/v1beta1/nodes/' + NODE))
    age = datetime.now(timezone.utc) - datetime.fromisoformat(metrics['timestamp'])
    require(-5 <= age.total_seconds() <= 90, 'stale 02 memory sample')

    def kib(value):
        require(re.fullmatch(r'[1-9]\d*Ki', value), 'unrecognised memory units')
        return int(value[:-2])

    available = kib(node['status']['allocatable']['memory']) - kib(metrics['usage']['memory'])
    require(available > (7400 if cloud else 4500) * 1024, 'insufficient free memory on 02')
    require(not Path('/proc/swaps').read_text().splitlines()[1:], 'local swap must be off for a restore')


def placement():
    return {
        'nodeSelector': {'kubernetes.io/hostname': NODE},
        'tolerations': [
            {'key': 'node.kubernetes.io/unschedulable', 'operator': 'Exists', 'effect': 'NoSchedule'},
            {'key': RESERVED, 'operator': 'Equal', 'value': 'pending', 'effect': 'NoSchedule'},
        ],
    }


def create(ns, kind, name, spec, labels=None):
    obj = {'apiVersion': 'networking.k8s.io/v1' if kind == 'NetworkPolicy' else 'v1', 'kind': kind,
           'metadata': {'namespace': ns, 'name': name, 'labels': {OWNER: ns, **(labels or {})}},
           'spec': spec}
    return json.loads(run('create', '-f', '-', '-o', 'json', data=obj))


def quarantine(ns):
    require(re.fullmatch('lab-recovery-[0-9a-f]{12}', ns), 'invalid recovery namespace')
    policy = create(ns, 'NetworkPolicy', 'no-traffic', {
        'podSelector': {}, 'policyTypes': ['Ingress', 'Egress'], 'ingress': [], 'egress': []})
    require(policy['spec']['podSelector'] == {} and not policy['spec'].get('ingress')
            and not policy['spec'].get('egress') and set(policy['spec']['policyTypes']) == {'Ingress', 'Egress'},
            'isolation policy changed')


def remove_namespace(name, uid):
    require(re.fullmatch('lab-recovery-[0-9a-f]{12}', name) and uid, 'unexpected cleanup target')
    current = get(None, 'namespace', name)
    meta = current['metadata']
    require(meta['uid'] == uid and meta['labels'].get(OWNER) == name, 'recovery namespace changed')
    run('delete', '--raw=/api/v1/namespaces/' + name, '-f', '-', data={
        'apiVersion': 'v1', 'kind': 'DeleteOptions', 'preconditions': {'uid': uid}})
    wait_for(lambda: not run('get', 'namespace', name, '--ignore-not-found', '-o', 'name').strip(),
             'recovery namespace is still terminating', 120, 2)


@contextmanager
def isolated_namespace():
    name = 'lab-recovery-' + secrets.token_hex(6)
    labels = {OWNER: name, 'pod-security.kubernetes.io/enforce': 'restricted'}
    obj = {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': name, 'labels': labels}}
    created = json.loads(run('create', '-f', '-', '-o', 'json', data=obj))
    uid = created['metadata']['uid']
    try:
        require(labels.items() <= created['metadata']['labels'].items(), 'namespace isolation missing')
        quarantine(name)
        print('Isolated exercise', name, flush=True)
        yield name
    finally:
        remove_namespace(name, uid)
        print('PASS disposable namespace removed', flush=True)


def ready_endpoint(ns, service, uid):
    slices = get(ns, 'endpointslices', '-l', 'kubernetes.io/service-name=' + service)['items']
    endpoints = [e for item in slices for e in item.get('endpoints') or []]
    if not endpoints:
        return None
    require(len(endpoints) == 1 and endpoints[0].get('targetRef', {}).get('uid') == uid,
            'unexpected database endpoint')
    conditions = endpoints[0]['conditions']
    return conditions.get('ready') is True and not conditions.get('terminating')
