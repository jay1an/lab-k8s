"""Stage only immutable code and exercise it on 02 without live storage or credentials."""
import json
from pathlib import Path
import secrets
import subprocess
import time

import paper_receiver as receiver
from control02 import cloud_runtime_target as images
from lab_health import papers
from r59.cloud import k, require

IMAGES = {role: images.alias(role, digest) for _, digest, role in images.images.values()}
COMMANDS = {
    'db': ['postgres', '--version'],
    'redis': ['redis-server', '--version'],
    'web': ['nginx', '-v'],
    'app': ['/usr/bin/python3', '-IB', '/opt/lab-papers/paper_v2_runtime.py', 'trial'],
}


def api(*args, body=None, optional=False):
    """Keep manifests, application arguments and raw errors out of the operator log."""
    result = subprocess.run(
        [*k, '--request-timeout=15s', *args],
        input=json.dumps(body) if body is not None else None,
        capture_output=True, text=True, timeout=22,
    )
    require(result.returncode == 0, 'Cloud API request failed during ' + args[0])
    if optional and not result.stdout.strip():
        return None
    return json.loads(result.stdout)


def get(resource, optional=False):
    flags = ['--ignore-not-found'] if optional else []
    return api('get', resource, *flags, '-o', 'json', optional=optional)


def evict(name, uid):
    """A replacement with the same name must survive, even after an API timeout."""
    url = f'/api/v1/namespaces/{papers.NAMESPACE}/pods/{name}/eviction'
    request = dict(apiVersion='policy/v1', kind='Eviction',
                   metadata=dict(namespace=papers.NAMESPACE, name=name),
                   deleteOptions=dict(preconditions=dict(uid=uid)))
    result = api('create', '--raw', url, '-f', '-', body=request)
    require(result.get('status') == 'Success', 'Cloud eviction not confirmed')


def package():
    data = {}
    for item in papers.ITEMS:
        path = item['path']
        source = (Path(__file__).with_name(path) if '/' not in path
                  else receiver.SOURCE.parents[1] / path)
        data[item['key']] = source.read_bytes().decode()
    name = papers.CONFIGS[receiver.NEW]
    config = dict(apiVersion='v1', kind='ConfigMap', immutable=True, data=data,
                  metadata=dict(name=name, namespace=papers.NAMESPACE, labels=papers.OWNER))
    papers.validate_config(config, name)
    return config


def stage(pin):
    name = papers.CONFIGS[pin]
    config = get('configmap/' + name, optional=True)
    if not config:
        require(pin == receiver.NEW, 'previous immutable code missing, cannot roll back')
        config = api('create', '-o', 'json', '-f', '-', body=package())
    require(papers.validate_config(config, name) == pin, 'unexpected candidate version')


def probe(template, pin):
    name = 'paper-export-test-' + secrets.token_hex(6)
    mounts = [papers.MOUNT, {'name': 'scratch', 'mountPath': '/tmp'}]
    config = {'name': papers.CONFIGS[pin], 'items': papers.ITEMS, 'defaultMode': 0o644}
    containers = []
    for item in template['containers']:
        role = item['name']
        require(item['image'] == IMAGES[role] and item['imagePullPolicy'] == 'Never', 'unexpected image')
        uid = item['securityContext']['runAsUser']
        require(uid > 0 and (role != 'app' or uid == 99), 'unexpected trial identity')
        containers.append(dict(
            name=role, image=IMAGES[role], imagePullPolicy='Never', command=COMMANDS[role],
            securityContext=dict(runAsUser=uid, runAsGroup=uid, readOnlyRootFilesystem=True,
                                 allowPrivilegeEscalation=False, capabilities={'drop': ['ALL']}),
            resources=item['resources'],
            volumeMounts=mounts if role == 'app' else [],
        ))
    require(sorted(c['name'] for c in containers) == sorted(IMAGES), 'unexpected containers')
    spec = dict(nodeSelector={'kubernetes.io/hostname': 'lab-control-02'}, tolerations=template['tolerations'],
                securityContext=dict(runAsNonRoot=True, seccompProfile={'type': 'RuntimeDefault'}))
    spec.update(containers=containers, restartPolicy='Never', activeDeadlineSeconds=90,
                enableServiceLinks=False, automountServiceAccountToken=False, terminationGracePeriodSeconds=3,
                volumes=[dict(name='scratch', emptyDir=dict(medium='Memory', sizeLimit='32Mi')),
                         dict(name='papers-code', configMap=config)])
    return dict(apiVersion='v1', kind='Pod', spec=spec,
                metadata=dict(name=name, labels={'app': 'paper-export-test'}))


def image_ids(pod):
    return {c['name']: c['imageID'] for c in pod['status']['containerStatuses']}


def rehearse(template, live, pin):
    stage(pin)
    deny = get('networkpolicy/deny-default')['spec']
    require(deny == dict(podSelector={}, policyTypes=['Ingress', 'Egress']), 'Cloud network isolation changed')
    pod = probe(template, pin)
    name = pod['metadata']['name']
    obj = api('create', '-o', 'json', '-f', '-', body=pod)
    uid = obj['metadata']['uid']
    try:
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            observed = get('pod/' + name)
            require(observed['metadata']['uid'] == uid, 'probe was replaced')
            if observed['status']['phase'] in ('Succeeded', 'Failed'):
                break
            time.sleep(1)
        require(observed['status']['phase'] == 'Succeeded'
                and observed['spec']['nodeName'] == 'lab-control-02'
                and image_ids(observed) == image_ids(live), 'cached images or export trial failed')
        print('PASS all four offline images and isolated ZIP byte comparison on 02')
    finally:
        evict(name, uid)
        deadline = time.monotonic() + 35
        while get('pod/' + name, optional=True):
            require(time.monotonic() < deadline, 'check temporary probe removal')
            time.sleep(1)
        print('PASS disposable probe removed')
