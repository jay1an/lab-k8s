"""Tigera may be down even while its last Calico conditions all say Available."""

import math

from . import age_seconds, check, observe, Result
from release_inventory import inspect, MIB, WARN_MIB, LIMIT_MIB


def operator(kube, now=None):
    rows = kube.rows(
        'pods',
        [
            '.metadata.deletionTimestamp',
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
    _, name, ready, restarts, reason, last = live[0]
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


def cache(kube):
    view = inspect(kube.table)
    total = view.upper_bound / MIB
    detail = f'后端 {view.count} 片，门户 {len(view.portals)} 版，内容上界 {total:g} MiB'
    status = 'ok'
    if total >= WARN_MIB:
        status = 'warn'
        detail += f'，新增版本预算 {LIMIT_MIB} MiB，请检查未引用的发布包'
    yield Result('control.cache', '发布缓存', status, detail)


def health(kube):
    for key, name, read in (
        ('network.operator', '网络管理组件', operator),
        ('network.calico', '集群网络', controllers),
        ('control.cache', '发布缓存', cache),
    ):
        yield from observe(key, name, lambda: read(kube), '检查集群连通性、读取权限和资源格式')
