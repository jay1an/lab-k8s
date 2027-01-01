"""Summarize frequently reconciled resources without guessing who made a request."""

from collections import Counter
from dataclasses import dataclass, field
import re

from . import Result

GROUP = re.compile(r'[{,]group="([^"\\]*)"(?=[,}])')
WRITE_VERBS = {'APPLY', 'PATCH', 'POST', 'PUT', 'DELETE', 'DELETECOLLECTION'}
READS = {
    'namespaces': '',
    'recurringjobs': 'longhorn.io',
    'persistentvolumes': '',
    'persistentvolumeclaims': '',
}
PRODUCERS = {
    'deployments': 'apps',
    'replicasets': 'apps',
    'statefulsets': 'apps',
    'daemonsets': 'apps',
    'jobs': 'batch',
    'cronjobs': 'batch',
}
NETWORK = {
    'felixconfigurations': 'crd.projectcalico.org',
    'bgpconfigurations': 'crd.projectcalico.org',
}
LABEL = '控制面常见请求'


@dataclass
class Activity:
    """One sample only. Report request attempts, including misses, not storage transactions."""

    requests: Counter[tuple[str, str]] = field(default_factory=Counter)
    missing_jobs: int = 0
    incomplete: bool = False

    def record(self, series, fields, status, count):
        if fields['dry_run'] or fields['subresource']:
            return
        resource, verb = fields['resource'], fields['verb']
        if resource in READS and (verb == 'GET' or (
            verb == 'LIST' and resource in ('namespaces', 'recurringjobs')
        )):
            expected = READS[resource]
        elif verb == 'LIST' and (resource == 'pods' or resource in PRODUCERS):
            expected = PRODUCERS.get(resource, '')
        elif resource in NETWORK and verb in ('APPLY', 'PATCH'):
            expected = NETWORK[resource]
        else:
            return

        groups = GROUP.findall(series)
        if len(groups) != 1:
            self.incomplete = True
        elif groups[0] == expected:
            self.requests[resource, verb] += count
            if resource == 'recurringjobs' and verb == 'GET' and status == '404':
                self.missing_jobs += count

    def results(self):
        if self.incomplete:
            yield Result('control.activity', LABEL, 'warn', '资源标签不完整，跳过分类统计')
            return
        if not self.requests:
            return
        counts = self.requests
        details = []
        for resource, name in [('namespaces', '命名空间'), ('recurringjobs', 'Longhorn 备份计划')]:
            single, batch = counts[resource, 'GET'], counts[resource, 'LIST']
            if single or batch:
                missing = f'（404 共 {self.missing_jobs} 次）' if resource == 'recurringjobs' and self.missing_jobs else ''
                details.append(f'{name}单查 {single} 次{missing}、列举 {batch} 次')
        pv, pvc = counts['persistentvolumes', 'GET'], counts['persistentvolumeclaims', 'GET']
        if pv or pvc:
            details.append(f'卷和卷声明单查各 {pv} 次' if pv == pvc else f'卷单查 {pv} 次、卷声明单查 {pvc} 次')
        pods = counts['pods', 'LIST']
        producers = sum(counts[item, 'LIST'] for item in PRODUCERS)
        if pods or producers:
            details.append(f'全体客户端列举 Pod {pods} 次、六类工作负载控制器 {producers} 次')
        network = sum(counts[item, verb] for item in NETWORK for verb in ('APPLY', 'PATCH'))
        if network:
            details.append(f'Calico 的 Felix 和 BGP 配置应用请求共 {network} 次')
        if details:
            yield Result('control.activity', LABEL, 'ok', '。'.join(details))
