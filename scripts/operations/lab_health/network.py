"""Tigera may be down even while its last Calico conditions all say Available."""

import json
import math
import re

from . import age_seconds, check, dav_cache, observe, Result
from release_inventory import inspect, MIB, WARN_MIB, LIMIT_MIB


def operator(kube, now=None):
    rows = kube.rows(
        'pods',
        [
            '.metadata.deletionTimestamp',
            '.metadata.name',
            '.status.containerStatuses[0].state.running.startedAt',
            '.spec.containers[0].resources.limits.memory',
            '.status.containerStatuses[0].name',
            '.status.containerStatuses[0].ready',
            '.status.containerStatuses[0].restartCount',
            '.status.containerStatuses[0].lastState.terminated.reason',
            '.status.containerStatuses[0].lastState.terminated.finishedAt',
        ],
        '-n',
        'tigera-operator',
        '-l',
        'k8s-app=tigera-operator',
    )
    live = [row for row in rows if not row[0]]
    key, label = 'network.operator', '网络管理组件'
    if len(live) != 1:
        yield Result(key, label, 'fail', '未找到唯一的 Tigera 管理实例')
        return
    _, pod, started, limit, name, ready, restarts, reason, last = live[0]
    previous = '上次触及内存上限' if reason == 'OOMKilled' else '上次退出'
    if name != 'tigera-operator' or ready != 'true':
        suffix = f'，{previous}' if reason == 'OOMKilled' else ''
        yield Result(key, label, 'fail', 'Tigera 未就绪' + suffix + '，检查发布缓存及容器状态')
        return
    recent = False
    if last or int(restarts):
        elapsed = age_seconds(last, now)
        recent = not math.isfinite(elapsed) or elapsed <= 3600
    yield check(
        key,
        label,
        not recent,
        'Tigera 就绪',
        f'Tigera 已就绪，{previous}在近一小时内或时间未知',
        warning=True,
    )

    yield from observe(
        'network.memory',
        '网络管理组件内存',
        lambda: memory(kube, pod, started, limit, now),
        '核对指标服务、读取权限和容器内存上限',
    )


def memory_bytes(text):
    value = re.fullmatch(r'([0-9]+)(Ki|Mi|Gi)?', text)
    if not value:
        raise ValueError('unsupported memory quantity')
    return int(value[1]) * {None: 1, 'Ki': 1024, 'Mi': MIB, 'Gi': 1024 * MIB}[value[2]]


def memory(kube, pod, started, limit, now=None):
    key, label = 'network.memory', '网络管理组件内存'
    if not re.fullmatch('tigera-operator-[a-z0-9-]+', pod):
        raise ValueError('unexpected network controller')
    metrics = json.loads(kube.raw('/apis/metrics.k8s.io/v1beta1/namespaces/tigera-operator/pods/' + pod))
    (current,) = metrics['containers']
    if (
        metrics['metadata']['name'] != pod
        or metrics['metadata']['namespace'] != 'tigera-operator'
        or current['name'] != 'tigera-operator'
    ):
        raise ValueError('metrics owner mismatch')
    # The same Pod name survives a container restart. Do not attribute its
    # pre-crash reading to the replacement network controller.
    age, uptime = age_seconds(metrics['timestamp'], now), age_seconds(started, now)
    if not math.isfinite(uptime) or age > min(90, uptime):
        yield Result(key, label, 'warn', '等待当前进程的新样本')
        return
    upper = memory_bytes(limit)
    usage = memory_bytes(current['usage']['memory'])
    if min(upper, usage) <= 0:
        raise ValueError('invalid memory reading')
    state = 'warn' if usage * 10 >= upper * 9 else 'ok'
    detail = f'工作集 {usage / MIB:.0f} MiB，上限 {upper / MIB:g} MiB'
    if state == 'warn':
        detail += '，检查发布缓存和近期走势'
    yield Result(key, label, state, detail)


def controllers(kube):
    items = kube.get('tigerastatus.operator.tigera.io')['items']
    expected = {'calico', 'apiserver', 'ippools', 'tiers'}
    ready = set()
    for item in items:
        flags = {x['type']: x['status'] for x in item['status']['conditions']}
        if (
            flags.get('Available') == 'True'
            and flags.get('Progressing') == flags.get('Degraded') == 'False'
        ):
            ready.add(item['metadata']['name'])
    yield check(
        'network.calico',
        '集群网络',
        expected <= ready and len(ready) == len(items),
        f'Calico 报告 {len(ready)} 项可用',
        '核对 tigerastatus 和节点网络服务',
    )


def cache(kube, *, student_cache=False):
    view = inspect(kube.table)
    total = view.upper_bound / MIB
    detail = (
        f'中心服务 {view.count} 片，门户 {len(view.portals)} 份配置，内容上界 {total:g} MiB，'
        f'总上限 {LIMIT_MIB} MiB，可新增 {view.remaining / MIB:g} MiB'
    )
    status = 'ok'
    if total >= WARN_MIB:
        status = 'warn'
        detail += '，请检查未引用的发布包'
    yield Result('control.cache', '中心发布缓存', status, detail)
    if student_cache:
        yield from observe(
            'control.student_cache', '个人网盘程序缓存', lambda: dav_cache.summary(kube, view),
            '检查学生空间列表、发布清单和读取权限，个人分片未计入合计',
        )


def health(kube, *, student_cache=False):
    for key, name, read in (
        ('network.operator', '网络管理组件', operator),
        ('network.calico', '集群网络', controllers),
        ('control.cache', '中心发布缓存', lambda target: cache(target, student_cache=student_cache)),
    ):
        yield from observe(key, name, lambda: read(kube), '检查集群连通性、读取权限和资源格式')
