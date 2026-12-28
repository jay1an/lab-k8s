"""Control-plane status. Only the explicit 'control' command reads etcd logs."""

import math

from . import Result, age_seconds, check, observe, etcd_log
from .hosts import CONTROL_NODE as NODE

COMPONENTS = ('kube-apiserver', 'kube-controller-manager', 'kube-scheduler', 'etcd')
WINDOW = 3600


def _rows(kube, resource, selector, fields):
    return kube.rows(resource, fields, '-n', 'kube-system', '--field-selector', selector)


def components(kube, now=None):
    fields = (
        '.metadata.name',
        '.status.containerStatuses[0].ready',
        '.status.containerStatuses[0].lastState.terminated.finishedAt',
    )
    rows = _rows(kube, 'pods', 'spec.nodeName=' + NODE, fields)
    pods = {name: (ready, end) for name, ready, end in rows}
    failed, recent = [], []
    for component in COMPONENTS:
        ready, end = pods.get(component + '-' + NODE, ('', ''))
        if ready != 'true':
            failed.append(component)
        if end:
            age = age_seconds(end, now)
            if not math.isfinite(age) or age <= WINDOW:
                recent.append(component)
    yield check('control.pods', '控制面组件', not failed, '4 项就绪', '检查 ' + ', '.join(failed))
    if not failed:
        yield check(
            'control.restarts',
            '控制面重启',
            not recent,
            '近一小时未见容器退出',
            '近期退出或时间异常，请核对 ' + ', '.join(recent),
            warning=True,
        )


def probes(kube, now=None):
    # Events can be aggregated over several days. Never treat an old cumulative
    # count as the number of failures during the last hour.
    name = 'kube-apiserver-' + NODE
    fields = ('.series.lastObservedTime', '.lastTimestamp', '.eventTime', '.metadata.creationTimestamp')
    rows = _rows(kube, 'events', 'involvedObject.name=' + name + ',reason=Unhealthy', fields)
    ages = [age_seconds(next((stamp for stamp in row if stamp), ''), now) for row in rows]
    recent = [age for age in ages if age <= WINDOW]
    if not all(map(math.isfinite, ages)):
        yield Result('control.probes', 'API 探针记录', 'warn', '探针事件时间异常，请核对时钟')
    elif recent:
        minutes = max(0, int(min(recent) / 60))
        yield Result(
            'control.probes',
            'API 探针记录',
            'warn',
            f'约 {minutes} 分钟前出现异常，请核对 etcd 写盘和近期重启',
        )
    else:
        yield Result('control.probes', 'API 探针记录', 'ok', '现存事件中近一小时无异常')


def ready(kube):
    yield check(
        'control.ready',
        'Kubernetes API',
        kube.raw('/readyz').strip() == 'ok',
        '就绪检查通过',
        '检查控制面和 etcd 连通性',
    )


def health(kube, *, details=False, disk=False, interval=None):
    for key, label, inspect in [
        ('ready', 'Kubernetes API', ready),
        ('pods', '控制面组件', components),
        ('probes', 'API 探针记录', probes),
    ]:
        yield from observe('control.' + key, label, lambda: inspect(kube), '检查控制面服务和读取权限')
    if details:

        def read_log():
            return etcd_log.summary(
                kube.etcd_lines(etcd_log.LOG_LIMIT), disk_node=NODE if disk else None, interval=interval,
            )

        yield from observe('etcd.sample', 'etcd 样本', read_log, '检查 01 的 etcd 容器及日志读取权限')
