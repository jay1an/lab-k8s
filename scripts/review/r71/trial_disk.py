"""One isolated, empty Home trial. No student or production volume is mounted."""
from contextlib import ExitStack
import copy
from datetime import datetime, timezone
import json
import re
import secrets
import subprocess
import time

NS = 'lab-longhorn-nas-test'
LH = 'longhorn-system'
CONTEXT = 'kubernetes-admin@lab-gpu-cloud'
GROUP = 'recurring-job-group.longhorn.io/coder-home'
LABEL = 'lab.example/trial'
OBJECTS = {
    'PersistentVolumeClaim': ('pvc', f'/api/v1/namespaces/{NS}/persistentvolumeclaims'),
    'Pod': ('pod', f'/api/v1/namespaces/{NS}/pods'),
    'StorageClass': ('sc', '/apis/storage.k8s.io/v1/storageclasses'),
}
COMPUTE = ('lab-t4-01', 'lab-t4-02')


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def k(*args, body=None):
    cmd = ['kubectl', '--context', CONTEXT, '--request-timeout=15s', *args]
    return subprocess.check_output(cmd, text=True, timeout=25,
                                   input=json.dumps(body) if body is not None else None).strip()


def get(kind, name, namespace=NS):
    raw = k('get', kind, name, '-n', namespace, '--ignore-not-found', '-o', 'json')
    return json.loads(raw) if raw else {}


def wait(check, description, timeout=180):
    stop = time.monotonic() + timeout
    while time.monotonic() < stop:
        result = check()
        if result:
            return result
        time.sleep(2)
    raise TimeoutError(description)


def preflight():
    context = subprocess.check_output(['kubectl', 'config', 'current-context'], text=True, timeout=10)
    require(context.strip() == CONTEXT, 'unexpected context')
    require(get('networkpolicy', 'isolate-trial')['spec'] == dict(podSelector={}, policyTypes=['Ingress', 'Egress'])
            and get('namespace', NS)['metadata']['labels']['pod-security.kubernetes.io/enforce'] == 'restricted',
            'trial namespace not isolated')
    # This test must never generate a backup or coincide with the nightly job.
    plan = get('recurringjobs.longhorn.io', 'coder-home-daily', LH)['spec']
    cron = get('cronjob', 'coder-home-daily', LH)
    now = datetime.now(timezone.utc)
    require(plan['groups'] == ['coder-home'] and plan['retain'] == 7 and
            plan['cron'] == cron['spec']['schedule'] == '5 18 * * *' and not cron['spec'].get('timeZone')
            and not cron.get('status', {}).get('active') and now.hour not in {17, 18}, 'daily job window or drift')
    config = get('sc', 'lab-home-longhorn')
    params = config['parameters']
    require(config['provisioner'] == 'driver.longhorn.io' and params['numberOfReplicas'] == '1'
            and not params['fromBackup'] and params['backupTargetName'] == 'nas-main'
            and not params.get('recurringJobSelector'), 'unexpected Home class')
    image = k('get', 'deployment', 'lab-runtime', '-n', 'lab-runtime-system', '-o',
              'jsonpath={.spec.template.spec.containers[0].env[?(@.name=="LAB_HOME_INIT_IMAGE")].value}')
    require(re.fullmatch('lab.local/cpu-dev@sha256:[a-f0-9]{64}', image), 'expected pinned initializer')
    for node in COMPUTE:
        row = get('node', node)
        require(not row['spec'].get('unschedulable') and
                any(image in entry.get('names', []) for entry in row['status'].get('images', [])), 'cache or scheduling')
    return params, image


def cleanup(kind, name, uid, trial):
    short, prefix = OBJECTS[kind]
    obj = get(short, name)
    if not obj:
        return
    meta = obj['metadata']
    require(meta['uid'] == uid and meta['labels'].get(LABEL) == trial, 'trial object replaced')
    k('delete', '--raw=' + prefix + '/' + name, '-f', '-',
      body=dict(apiVersion='v1', kind='DeleteOptions', preconditions=dict(uid=uid)))
    wait(lambda: not get(short, name), 'clean ' + short)


def create(stack, trial, obj):
    kind = obj['kind']
    require(kind in OBJECTS, 'unexpected trial kind')
    meta = obj['metadata']
    meta.setdefault('labels', {})[LABEL] = trial
    if kind != 'StorageClass':
        meta['namespace'] = NS
    created = json.loads(k('create', '-n', NS, '-f', '-', '-o', 'json', body=obj))
    stack.callback(cleanup, kind, meta['name'], created['metadata']['uid'], trial)
    return created


def wait_group(pv, claim):
    volume = get('volumes.longhorn.io', pv, LH)
    if not volume or volume['metadata'].get('labels', {}).get(GROUP) != 'enabled':
        return False
    binding = volume['status']['kubernetesStatus']
    require(binding['namespace'] == NS and binding['pvcName'] == claim and binding['pvName'] == pv and
            volume['spec']['backupTargetName'] == 'nas-main' and not volume['spec'].get('fromBackup')
            and not volume['status'].get('lastBackupAt'), 'unexpected volume binding or backup')
    return True


def check_node(pod, trial, image, node, pvc, index):
    spec = pod['spec']
    sec = spec['securityContext']
    uid = sec['runAsUser']
    container, = spec['containers']
    require(spec['automountServiceAccountToken'] is False and not spec.get('initContainers')
            and not any(spec.get(k) for k in ('hostNetwork', 'hostPID', 'hostIPC', 'nodeName'))
            and sec['runAsNonRoot'] and uid == sec['runAsGroup'] == sec['fsGroup'] and 200000 <= uid <= 999999
            and container['securityContext']['privileged'] is False
            and container['securityContext']['allowPrivilegeEscalation'] is False
            and spec['volumes'] == [dict(name='home', persistentVolumeClaim=dict(claimName=pvc))]
            and container['volumeMounts'] == [dict(name='home', mountPath='/home')]
            and container['command'][:2] == ['/bin/sh', '-c'], 'unexpected initializer')
    spec['nodeSelector']['kubernetes.io/hostname'] = node
    container.update(image=image, imagePullPolicy='Never')
    # Require both machines to observe the same file as the enrolled account.
    marker = '/home/dev/.r71-' + trial
    if index == 0:
        command = f'umask 077\nset -C\nprintf %s {trial} > {marker}'
    else:
        command = f'test "$(cat {marker})" = {trial}\ntest "$(stat -c %u {marker})" = {uid}\nrm -- {marker}'
    container['command'][2] += '\nset -eu\n' + command + '\n'
    spec['activeDeadlineSeconds'] = 150
    with ExitStack() as group:
        pod['metadata']['name'] = trial + '-' + str(index)
        created = create(group, trial, pod)

        def finished():
            obj = get('pod', created['metadata']['name'])
            require(obj['metadata']['uid'] == created['metadata']['uid'], 'trial pod changed')
            phase = obj['status'].get('phase')
            if phase == 'Failed':
                raise RuntimeError('non-root Home initialization failed on ' + node)
            return phase == 'Succeeded' and obj['spec']['nodeName'] == node

        wait(finished, 'initialization on ' + node)
        print('PASS registered UID and Home/dev on', node, flush=True)


def rehearse(home, initializer):
    params, image = preflight()
    trial = 'r71-home-' + secrets.token_hex(6)
    name = home['metadata']['name']
    labels = home['metadata']['labels']
    require(re.fullmatch('home-[a-f0-9]{32}', name) and labels[GROUP] == 'enabled'
            and labels['recurring-job.longhorn.io/source'] == 'enabled' and
            set(home['spec']) == {'storageClassName', 'accessModes', 'volumeMode', 'resources'}
            and home['spec']['accessModes'] == ['ReadWriteMany'] and home['spec']['volumeMode'] == 'Filesystem',
            'expected fresh RWX claim')
    print('Trial', trial, flush=True)
    with ExitStack() as stack:
        create(stack, trial, dict(apiVersion='storage.k8s.io/v1', kind='StorageClass', metadata=dict(name=trial),
                                  provisioner='driver.longhorn.io', parameters=params,
                                  reclaimPolicy='Delete', volumeBindingMode='Immediate'))
        home['spec'].update(storageClassName=trial, resources=dict(requests=dict(storage='1Gi')))
        created = create(stack, trial, home)
        uid = created['metadata']['uid']
        pv = 'pvc-' + uid
        wait(lambda: get('pvc', name)['status'].get('phase') == 'Bound', 'claim binding')
        spec = get('pv', pv)['spec']
        require(spec['storageClassName'] == trial and spec['persistentVolumeReclaimPolicy'] == 'Delete'
                and spec['claimRef']['uid'] == uid and spec['claimRef']['namespace'] == NS
                and spec['csi']['volumeHandle'] == pv, 'trial claim identity')
        wait(lambda: wait_group(pv, name), 'Longhorn group selection', 90)
        print('PASS automatic shared daily membership on an empty 1 GiB trial disk, no scheduled run', flush=True)
        pod = initializer(uid)
        for index, node in enumerate(COMPUTE):
            check_node(copy.deepcopy(pod), trial, image, node, name, index)
        require(wait_group(pv, name), 'lost backup selection')
    wait(lambda: not get('pv', pv) and not get('volumes.longhorn.io', pv, LH), 'CSI cleanup')
    print('PASS trial Pods, PVC, PV, Longhorn volume and temporary storage class removed')
