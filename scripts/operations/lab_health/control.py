"""Control-plane status. Only the explicit 'control' command reads etcd logs."""
from datetime import datetime, timedelta, timezone
import json
import math
import re

from . import Result, age_seconds, check, observe

NODE = 'lab-control-01'
COMPONENTS = ('kube-apiserver', 'kube-controller-manager', 'kube-scheduler', 'etcd')
WINDOW = 3600
LOG_LIMIT = 20000


def _rows(kube, resource, selector, fields):
    return kube.rows(resource, fields, '-n', 'kube-system', '--field-selector', selector)


def components(kube, now=None):
    fields = ('.metadata.name', '.status.containerStatuses[0].ready',
              '.status.containerStatuses[0].lastState.terminated.finishedAt')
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
        yield check('control.restarts', '控制面重启', not recent, '近一小时未见容器退出',
                    '近期退出或时间异常，请核对 ' + ', '.join(recent), warning=True)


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
        yield Result('control.probes', 'API 探针记录', 'warn',
                     f'约 {minutes} 分钟前出现异常，请核对 etcd 写盘和近期重启')
    else:
        yield Result('control.probes', 'API 探针记录', 'ok', '现存事件中近一小时无异常')


def ready(kube):
    yield check('control.ready', 'Kubernetes API', kube.raw('/readyz').strip() == 'ok',
                '就绪检查通过', '检查控制面和 etcd 连通性')


def duration_ms(text):
    match = re.fullmatch(r'(\d+(?:\.\d+)?)(s|ms|µs|us|μs)', str(text))
    if not match:
        return None
    number, unit = match.groups()
    return float(number) * {'s': 1000, 'ms': 1}.get(unit, 0.001)


def etcd_summary(lines):
    """Report timings and counts only. Never emit raw log lines or request fields."""
    times = []
    slow = delayed = apply = parsed = 0
    first = last = None
    for raw in lines:
        try:
            row = json.loads(raw)
            stamp = datetime.fromisoformat(row['ts'].replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                continue
            message = row['msg']
        except (ValueError, KeyError, AttributeError, TypeError):
            continue
        parsed += 1
        first = min(first or stamp, stamp)
        last = max(last or stamp, stamp)
        if message == 'slow fdatasync':
            slow += 1
            duration = duration_ms(row.get('took'))
            if duration is not None:
                times.append(duration)
        elif message == 'waiting for ReadIndex response took too long, retrying':
            delayed += 1
        elif message == 'apply request took too long':
            apply += 1
    if not parsed:
        yield Result('etcd.sample', 'etcd 时间范围', 'warn', '当前日志没有可识别的时间记录')
        return
    local = timezone(timedelta(hours=8))
    begin = first.astimezone(local).strftime('%m-%d %H:%M')
    end = last.astimezone(local).strftime('%m-%d %H:%M')
    span = f'{begin} 至 {end} UTC+8，近 24 小时内 {parsed} 条有效记录'
    if parsed < len(lines):
        span += f'，跳过 {len(lines) - parsed} 行非结构化内容'
    if len(lines) >= LOG_LIMIT:
        span += f'，只读取最近 {LOG_LIMIT} 行'
    partial = len(lines) >= LOG_LIMIT or parsed < len(lines)
    yield Result('etcd.sample', 'etcd 样本', 'warn' if partial else 'ok', span)
    detail = f'慢同步 {slow} 次'
    if times:
        detail += f'，最慢 {max(times):.0f} ms'
    if len(times) != slow:
        detail += '，部分耗时无法解析'
    yield Result('etcd.sync', 'etcd 写盘', 'warn' if slow else 'ok', detail)
    yield Result('etcd.latency', 'etcd 读写延迟', 'warn' if delayed or apply else 'ok',
                 f'读索引超时重试 {delayed} 次，应用请求延迟 {apply} 次。一次停顿可产生多条记录')


def health(kube, *, details=False):
    for key, label, inspect in [('ready', 'Kubernetes API', ready), ('pods', '控制面组件', components),
                                ('probes', 'API 探针记录', probes)]:
        yield from observe('control.' + key, label, lambda: inspect(kube), '检查控制面服务和读取权限')
    if details:
        yield from observe('etcd.sample', 'etcd 样本', lambda: etcd_summary(kube.etcd_lines(LOG_LIMIT)),
                           '检查 01 的 etcd 容器及日志读取权限')
