"""Isolated recovery Pod. Input travels via kubectl exec, never through a shared disk."""
from contextlib import contextmanager
import subprocess

from . import kube, postgres
from .kube import require

POD = 'recover'
DB_LABEL = {'component': 'restore-check'}


def memory(name, limit):
    return {'name': name, 'emptyDir': {'medium': 'Memory', 'sizeLimit': limit}}


def spec(*, database=True):
    return {
        **kube.placement(), 'restartPolicy': 'Never', 'activeDeadlineSeconds': 1500,
        'automountServiceAccountToken': False, 'enableServiceLinks': False,
        'terminationGracePeriodSeconds': 3,
        'securityContext': {'fsGroup': 999, 'runAsNonRoot': True, 'seccompProfile': {'type': 'RuntimeDefault'}},
        'volumes': [memory('platform-pg', '800Mi')] if database else [],
        'containers': [postgres.trial_container()] if database else [],
    }


def validate(candidate, returned):
    """Admission may default Pod fields, but may not add storage, sidecars or access."""
    require(returned.get('automountServiceAccountToken') is False
            and returned.get('enableServiceLinks') is False and returned['restartPolicy'] == 'Never'
            and returned.get('nodeSelector') == kube.placement()['nodeSelector']
            and returned.get('serviceAccountName', 'default') == 'default'
            and returned.get('securityContext') == candidate['securityContext']
            and returned['activeDeadlineSeconds'] <= 1500
            and not any(returned.get(k) for k in ('initContainers', 'hostNetwork', 'hostPID', 'hostIPC',
                                                  'shareProcessNamespace', 'ephemeralContainers')),
            'isolation or placement changed')
    for field in ('hostAliases', 'dnsConfig', 'dnsPolicy'):
        if field in candidate:
            require(returned.get(field) == candidate[field], 'isolated name resolution changed')
    require(returned['volumes'] == candidate['volumes'] and
            all(set(v) == {'emptyDir', 'name'} and v['emptyDir']['medium'] == 'Memory'
                and v['emptyDir'].get('sizeLimit') for v in returned['volumes']), 'unexpected mount')
    actual = returned['containers']
    require(len(actual) == len(candidate['containers']), 'unexpected sidecar')
    for item, expected in zip(actual, candidate['containers'], strict=True):
        require(all(item.get(field) == expected.get(field)
                    for field in ('image', 'name', 'command', 'args', 'env', 'envFrom', 'volumeMounts'))
                and item.get('imagePullPolicy') == 'Never', 'unapproved container')
        security = item['securityContext']
        require(security.get('readOnlyRootFilesystem') and security.get('runAsUser', 0) > 0
                and security.get('allowPrivilegeEscalation') is False and not security.get('privileged')
                and security['capabilities'] == {'drop': ['ALL']}, 'privilege change')
    if actual[0]['name'] == postgres.DB:
        require(actual[0]['readinessProbe'] == postgres.PROBE, 'unexpected readiness probe')


class Exercise:
    def __init__(self, namespace, candidate):
        self.ns = namespace
        self.candidate = candidate
        self.uid = None

    def prepare(self):
        # No consumer can reach this Service. The database binds only to loopback.
        if self.candidate['containers'][0]['name'] == postgres.DB:
            kube.create(self.ns, 'Service', 'check-db', {'selector': DB_LABEL,
                        'ports': [{'name': 'postgres', 'port': 5432, 'targetPort': 5432}]})
        pod = kube.create(self.ns, 'Pod', POD, self.candidate, DB_LABEL)
        self.uid = pod['metadata']['uid']
        validate(self.candidate, pod['spec'])
        kube.wait_for(self.running, 'disposable Pod did not start on 02', 100, 2)

    def running(self):
        pod = kube.get(self.ns, 'pod', POD)
        require(pod['metadata']['uid'] == self.uid, 'exercise Pod changed')
        for c in pod['status'].get('containerStatuses', []):
            state = c.get('state', {})
            if 'terminated' in state:
                code = state['terminated']['exitCode']
                detail = ' (out of memory)' if state['terminated'].get('reason') == 'OOMKilled' else ''
                raise kube.GuardError(f"exercise container stopped: {c['name']} exit {code}{detail}")
            if state.get('waiting', {}).get('reason') in ('ErrImageNeverPull', 'CreateContainerConfigError'):
                raise kube.GuardError('offline image or runtime unavailable: ' + c['name'])
        if pod['status']['phase'] != 'Running':
            return False
        require(pod['spec']['nodeName'] == kube.NODE, 'unexpected exercise node')
        validate(self.candidate, pod['spec'])
        return True

    def execute(self, container, *cmd, data=None, timeout=35):
        require(self.uid and self.ns.startswith('lab-recovery-'), 'not a disposable Pod')
        if data is not None:
            require(self.running(), 'exercise Pod unavailable')
        try:
            return kube.execute(self.ns, POD, container, *cmd, data=data, timeout=timeout)
        except kube.GuardError:
            raise kube.GuardError('exercise command failed: ' + container + '/' + cmd[0]) from None

    def transfer(self, container, source, target, names):
        """Bound operator memory use. Both the writer and reader must succeed."""
        require(names and self.running(), 'stopped exercise or missing input')
        # BusyBox tar creates a directory before its contents and immediately
        # applies its mode. The root-owned source may have 0555 directories.
        command = ['tar', '--mode=u+rwX', '-I', 'gzip -1', '-cf', '-', '-C', str(source), '--', *names]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as producer:
            with producer.stdout as stream:
                self.execute(container, 'tar', '-xzf', '-', '-C', target, data=stream, timeout=280)
            require(producer.wait() == 0, 'transfer producer failed')

    def expect_endpoint(self, expected):
        kube.wait_for(lambda: kube.ready_endpoint(self.ns, 'check-db', self.uid) is expected,
                      'restore Service did not reflect database availability', 40)
        require(self.running(), 'exercise stopped')
        print('  endpoint', 'ready' if expected else 'not ready', flush=True)


@contextmanager
def start(candidate):
    with kube.isolated_namespace() as namespace:
        exercise = Exercise(namespace, candidate)
        exercise.prepare()
        yield exercise


def check_probe():
    kube.check_headroom(cloud=False)
    _, parts = postgres.snapshot()
    with start(spec()) as exercise:
        server = postgres.RestoredPlatform(exercise)
        server.restore(parts)
        server.stop()
