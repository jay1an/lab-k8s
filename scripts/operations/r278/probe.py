"""Validate a homogeneous two-host group in disposable, storage-free pods."""
import argparse
import ipaddress
import json
import math
import re
from pathlib import Path
import secrets
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from compute_fleet import NODES
from release_bundle import context, k, require
from training_catalog import profiles

GPU = 'nvidia.com/gpu'


def selector(name, profile):
    return {'kubernetes.io/hostname': name, 'lab.example/role': 'compute',
            'lab.example/pool': 'gpu-' + profile['gpu_tier'],
            'lab.example/gpu-model': profile['node_model']}


def available(node, profile, cards):
    name = node['metadata']['name']
    expected = NODES.get(name)
    status = node['status']
    return (expected and expected.gpu_type_id == profile['gpu_type_id']
            and expected.cards == int(status['allocatable'].get(GPU, 0))
            and expected.cards >= cards and not node['spec'].get('unschedulable')
            and selector(name, profile).items() <= node['metadata']['labels'].items()
            and any(c['type'] == 'Ready' and c['status'] == 'True' for c in status['conditions']))


def select_pair(nodes, busy, requested, cards, environment, hosts):
    require(1 <= cards <= 4, 'supported group size is one to four cards per host')
    if hosts is not None:
        require(len(hosts) == 2 and len(set(hosts)) == 2, 'choose two different compute hosts')
    for profile in profiles():
        if ((requested and profile['gpu_type_id'] != requested)
                or (environment and profile['environment'] != environment)
                or cards > profile['max_cards']):
            continue
        matches = sorted(n['metadata']['name'] for n in nodes if available(n, profile, cards)
                         and n['metadata']['name'] not in busy
                         and (hosts is None or n['metadata']['name'] in hosts))
        if len(matches) >= 2:
            return profile, matches[:2]
    raise RuntimeError('no compatible idle pair, probe deferred')


def targets(requested, cards, environment=None, hosts=None):
    require(k('config', 'current-context') == context, 'unrecognized Kubernetes context')
    nodes = json.loads(k('get', 'nodes', '-o', 'json'))['items']
    busy = set()
    for pod in json.loads(k('get', 'pods', '-A', '-o', 'json'))['items']:
        if pod['status']['phase'] in ('Succeeded', 'Failed'):
            continue
        spec = pod['spec']
        if any(int(c.get('resources', {}).get('limits', {}).get(GPU, '0')) > 0
               for c in spec['containers'] + spec.get('initContainers', [])):
            require(spec.get('nodeName'), 'another GPU workload is waiting')
            busy.add(spec['nodeName'])
    return select_pair(nodes, busy, requested, cards, environment, hosts)


def pod(ns, rank, host, profile, cards, leader):
    workload = (HERE / 'collective.py').read_text()
    variables = dict(WORKLOAD=workload, PROFILE=json.dumps(profile), NODE_RANK=str(rank), CARDS=str(cards),
                     OMP_NUM_THREADS='1', HOME='/tmp', PYTHONUNBUFFERED='1', NCCL_SOCKET_IFNAME='=eth0',
                     GLOO_SOCKET_IFNAME='eth0', NCCL_IB_DISABLE='1', NCCL_DEBUG='WARN')
    peer = dict(value=leader) if rank else dict(valueFrom={'fieldRef': {'fieldPath': 'status.podIP'}})
    limits = {'cpu': '2', 'memory': '6Gi', GPU: str(cards), 'ephemeral-storage': '1Gi'}
    container = dict(name='check', image='lab.local/gpu-dev@' + profile['image_digest'],
                     imagePullPolicy='Never', resources={'requests': limits, 'limits': limits},
                     command=['/opt/py313/bin/python','-IBu','-c','import os;exec(os.environ["WORKLOAD"])'],
                     env=[dict(name=n, value=v) for n, v in variables.items()] + [dict(name='PEER', **peer)],
                     securityContext=dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True,
                                          capabilities={'drop': ['ALL']}),
                     volumeMounts=[dict(name='tmp', mountPath='/tmp'), dict(name='shm', mountPath='/dev/shm')])
    spec = dict(nodeSelector=selector(host, profile), automountServiceAccountToken=False, enableServiceLinks=False,
                activeDeadlineSeconds=240, terminationGracePeriodSeconds=5, restartPolicy='Never',
                priorityClassName='lab-batch', runtimeClassName='lab-nvidia-workspace',
                # The endpoints are numeric. Avoid waiting on a blocked DNS
                # resolver whenever torch performs a reverse lookup.
                dnsPolicy='None', dnsConfig={'nameservers':['127.0.0.1']},
                securityContext=dict(runAsNonRoot=True, runAsUser=31101, runAsGroup=31101,
                                     seccompProfile={'type': 'RuntimeDefault'}),
                volumes=[dict(name='tmp', emptyDir=dict(sizeLimit='768Mi')),
                         dict(name='shm', emptyDir=dict(medium='Memory', sizeLimit='512Mi'))],
                containers=[container])
    return dict(apiVersion='v1', kind='Pod', metadata=dict(name=f'peer-{rank}', namespace=ns,
                labels={'lab.example/probe': ns}), spec=spec)


def isolation(ns):
    participant = {'podSelector': {'matchLabels': {'lab.example/probe': ns}}}
    return dict(apiVersion='networking.k8s.io/v1', kind='NetworkPolicy',
                metadata=dict(name='participants', namespace=ns), spec=dict(
                    podSelector={}, policyTypes=['Ingress','Egress'],
                    ingress=[{'from':[participant], 'ports':[{'protocol':'TCP'}]}],
                    egress=[{'to':[participant], 'ports':[{'protocol':'TCP'}]}]))


def verify(logs, cards):
    require(len(logs) == 2, 'one log per host required')
    drivers = set()
    for rank, text in enumerate(logs):
        versions = [s[7:] for s in text.splitlines() if s.startswith('DRIVER ')]
        require(len(versions) == 1 and re.fullmatch(r'[0-9]{1,4}\.[0-9]{1,4}(?:\.[0-9]{1,4})?', versions[0]),
                'missing driver evidence')
        drivers.add(versions[0])
        verified = sorted(int(s.split()[-1]) for s in text.splitlines() if s.startswith('VERIFIED '))
        require(verified == list(range(rank*cards, (rank+1)*cards)), 'rank acknowledgement mismatch')
        tcp = [json.loads(s[4:]) for s in text.splitlines() if s.startswith('TCP ')]
        require(len(tcp)==1 and tcp[0]['source']==rank and math.isfinite(tcp[0]['median_gbit_s'])
                and tcp[0]['median_gbit_s']>0, 'incomplete TCP benchmark')
    rows = [json.loads(s[5:]) for s in logs[0].splitlines() if s.startswith('NCCL {')]
    require([r['mib'] for r in rows] == [1,16,64] and all(r['ranks']==cards*2 and r['p50_ms']>0
            and math.isfinite(r['p50_ms']) for r in rows), 'incomplete all-reduce benchmark')
    require(len(drivers) == 1, 'different driver versions, do not authorize')
    return drivers.pop()


def run(model, cards, environment=None, nodes=None):
    profile, hosts = targets(model, cards, environment, nodes)
    ns = 'lab-link-' + secrets.token_hex(7)
    print('Hosts', hosts, profile['gpu_type_id'], profile['environment'], 'GPUs per host', cards)
    print('Temporary namespace', ns)
    uid = k('create','-f','-','-o','jsonpath={.metadata.uid}',obj=dict(apiVersion='v1',kind='Namespace',
            metadata=dict(name=ns, labels={'pod-security.kubernetes.io/enforce':'restricted'})))
    try:
        k('create','-f','-',obj=isolation(ns))
        leader = None
        deadline = time.monotonic() + 250
        for rank, host in enumerate(hosts):
            k('create','-f','-',obj=pod(ns, rank, host, profile, cards, leader))
            if not rank:
                k('-n',ns,'wait','pod/peer-0','--for=jsonpath={.status.podIP}','--timeout=75s')
                leader = str(ipaddress.IPv4Address(k('-n',ns,'get','pod/peer-0','-o','jsonpath={.status.podIP}')))
        while time.monotonic() < deadline:
            items = json.loads(k('-n',ns,'get','pods','-o','json'))['items']
            phases = [p['status']['phase'] for p in items]
            if 'Failed' in phases or phases == ['Succeeded'] * 2:
                break
            time.sleep(1)
        logs = []
        for i, host in enumerate(hosts):
            logs.append(k('-n',ns,'logs',f'peer-{i}','--pod-running-timeout=5s'))
            print(host, logs[-1])
        require(phases == ['Succeeded'] * 2, 'collective incomplete')
        driver = verify(logs, cards)
        print('PASS both directions and all ranks, correct sums at all message sizes')
        fields = {key: profile[key] for key in ('gpu_type_id', 'environment', 'image_digest')}
        print('Candidate only', json.dumps(dict(fields, driver=driver, cards_per_node=cards, nodes=hosts)))
    finally:
        require(uid and k('get','ns',ns,'-o','jsonpath={.metadata.uid}')==uid, 'namespace identity changed')
        k('delete','namespace',ns,'--timeout=120s','--wait=true')
        print('Removed temporary namespace', ns)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model',help='catalog GPU type')
    parser.add_argument('--environment', help='catalog environment ID')
    parser.add_argument('--nodes', nargs=2, help='test exactly these two registered, idle hosts')
    parser.add_argument('--cards-per-node', type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    run(args.model, args.cards_per_node, args.environment, args.nodes)
