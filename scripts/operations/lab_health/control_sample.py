"""Two local reads, no persistent sampler or raw metric output."""

import http.client
import math
import re
import socket
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import partial
from typing import Callable

from . import Result, configmap_reads, control_latency
from .control_activity import Activity, WRITE_VERBS
from .etcd_log import Interval

START = 'process_start_time_seconds'
API = 'apiserver_request_total{'
CODE = re.compile(r'[{,]code="(0|[1-5][0-9]{2})"(?=[,}])')
REQUEST_FIELDS = re.compile(r'[{,](verb|resource|dry_run|subresource)="([^"\\]*)"(?=[,}])')
CONFIG_RESOURCES = {
    'namespaces',
    'limitranges',
    'resourcequotas',
    'networkpolicies',
    'rolebindings',
    'persistentvolumeclaims',
    'serviceaccounts',
}
WAL = 'etcd_disk_wal_fsync_duration_seconds'
BACKEND = 'etcd_disk_backend_commit_duration_seconds'
# Select actual cumulative buckets, never estimate percentiles from two averages.
BUCKET = '_bucket{le="0.128"}'
COUNTERS = {
    'etcd_server_proposals_committed_total',
    'etcd_server_proposals_failed_total',
    'etcd_server_slow_apply_total',
    'etcd_server_slow_read_indexes_total',
    'etcd_server_leader_changes_seen_total',
    WAL + '_count',
    WAL + BUCKET,
    BACKEND + '_count',
    BACKEND + BUCKET,
}
GAUGES = {
    'etcd_server_has_leader',
    'etcd_server_proposals_pending',
    'etcd_mvcc_db_total_size_in_bytes',
    'etcd_mvcc_db_total_size_in_use_in_bytes',
    'etcd_server_quota_backend_bytes',
}
MAX_BYTES = 2 << 20


def increases(first, last):
    # A new HTTP status or check outcome may appear. A missing series or
    # reset must not be hidden by an increase in another series.
    if not first.keys() <= last.keys():
        raise ValueError('lost counters')
    delta = {k: n - first.get(k, 0) for k, n in last.items()}
    if any(d < 0 for d in delta.values()):
        raise ValueError('counter reset')
    return delta


def counter(raw):
    value = float(raw)
    if not value.is_integer() or not 0 <= value < 2**53:
        raise ValueError('invalid counter')
    return int(value)


@dataclass(frozen=True)
class Snapshot:
    when: float
    start: float
    counts: dict[str, int]
    gauges: dict[str, int]
    storage: dict[str, int] | None
    captured: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    latency: dict[control_latency.TimeSeries, control_latency.Counts] | None = field(default_factory=dict)

    def change(self, earlier):
        if self.start != earlier.start or self.when <= earlier.when:
            raise ValueError('incompatible snapshots')
        return increases(earlier.counts, self.counts), self.when - earlier.when

    def config_reads(self, earlier):
        if earlier.storage == self.storage == {}:
            return {}
        if configmap_reads.complete(earlier.storage) and configmap_reads.complete(self.storage):
            try:
                return increases(earlier.storage, self.storage)
            except ValueError:
                pass  # An invalid optional counter must not suppress HTTP failures.
        return None


def storage_counters(lines):
    """Isolate optional API counters. None means malformed, {} means unavailable."""
    counts = {}
    for line in lines:
        if not line.startswith(configmap_reads.PREFIXES):
            continue
        try:
            series, raw = line.rsplit(None, 1)
            key = configmap_reads.key(series)
            if key in counts:
                return None
            if key is not None:
                counts[key] = counter(raw)
        except ValueError:
            return None
    return counts


def parse(text, *, api):
    start = None
    counts, gauges = {}, {}
    lines = text.splitlines()
    for line in lines:
        if not line.startswith((START + ' ', API if api else 'etcd_')):
            continue
        name, raw = line.rsplit(None, 1)
        if name == START:
            if start is not None:
                raise ValueError('duplicate start time')
            start = float(raw)
            continue
        if api:
            if not name.endswith('}') or not CODE.search(name):
                raise ValueError('missing request status')
        elif name not in COUNTERS and name not in GAUGES:
            continue
        if name in counts or name in gauges:
            raise ValueError('duplicate counter')
        target = gauges if name in GAUGES else counts
        target[name] = counter(raw)
    if start is None or not math.isfinite(start) or start <= 0 or not counts:
        raise ValueError('missing metrics')
    if not api:
        if counts.keys() != COUNTERS or gauges.keys() != GAUGES:
            raise ValueError('incomplete etcd metrics')
        if gauges['etcd_server_has_leader'] > 1 or not gauges['etcd_server_quota_backend_bytes']:
            raise ValueError('invalid etcd gauge')
        if gauges['etcd_mvcc_db_total_size_in_use_in_bytes'] > gauges['etcd_mvcc_db_total_size_in_bytes']:
            raise ValueError('inconsistent etcd size')
        if any(counts[key + BUCKET] > counts[key + '_count'] for key in (WAL, BACKEND)):
            raise ValueError('inconsistent bucket')
    if api:
        gauges = configmap_reads.inventory(lines, counter)
    storage = storage_counters(lines) if api else {}
    latency = control_latency.read(lines, counter) if api else {}
    return Snapshot(time.monotonic(), start, counts, gauges, storage, latency=latency)


def local_metrics():
    # The static pod binds only on 01. Ignore proxy variables and redirects.
    conn = http.client.HTTPConnection('127.0.0.1', 2381, timeout=4)
    try:
        conn.request('GET', '/metrics')
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError('unexpected status')
            payload = response.read(MAX_BYTES + 1)
            if len(payload) > MAX_BYTES or response.length:
                raise ValueError('unbounded or truncated metrics')
            return parse(payload.decode(), api=False)
    finally:
        conn.close()


def api_changes(first, last, *, activity=None):
    delta, seconds = last.change(first)
    errors = busy = writes = configuration = denied = 0
    complete = True
    lists = configmap_reads.Lists()
    for series, count in delta.items():
        if not count:
            continue
        status = CODE.search(series)[1]
        if status.startswith('5'):
            errors += count
        elif status == '429':
            busy += count
        fields = REQUEST_FIELDS.findall(series)
        row = dict(fields)
        if len(row) != 4 or len(fields) != 4:
            complete = False
            if activity is not None:
                activity.incomplete = True
            if row.get('resource') in (None, 'configmaps'):
                lists.unknown = True
            continue
        if activity is not None:
            activity.record(series, row, status, count)
        if row['verb'] == 'LIST' and row['resource'] == 'configmaps' and not row['subresource']:
            lists.record(series, count)
        if row['verb'] not in WRITE_VERBS or row['dry_run']:
            continue
        writes += count
        if row['subresource']:
            continue
        if row['verb'] in ('APPLY', 'PATCH') and row['resource'] in CONFIG_RESOURCES:
            configuration += count
        if (
            row['resource'] == 'persistentvolumes'
            and status == '403'
            and row['verb'] in ('APPLY', 'PATCH', 'PUT')
        ):
            denied += count
    reads, warning = lists.describe(last.config_reads(first))
    reads += configmap_reads.estimate(last.gauges)
    total = sum(delta.values())
    summary = (
        f'实际写请求 {writes} 次，其中常用配置应用 {configuration} 次，卷更新被拒 {denied} 次'
        if complete
        else '写请求标签不完整，未分类'
    )
    return Result(
        'control.requests',
        'API 请求变化',
        'warn' if errors or busy or denied or not complete or not total or warning else 'ok',
        f'{seconds:.1f} 秒新增 {total} 次，5xx {errors} 次，429 限流 {busy} 次。{summary}{reads}',
    )


def etcd_changes(first, last):
    delta, seconds = last.change(first)
    failed = delta['etcd_server_proposals_failed_total']
    committed = delta['etcd_server_proposals_committed_total']
    slow = delta['etcd_server_slow_apply_total']
    retries = delta['etcd_server_slow_read_indexes_total']
    changes = delta['etcd_server_leader_changes_seen_total']
    queue = last.gauges['etcd_server_proposals_pending']
    allocated = last.gauges['etcd_mvcc_db_total_size_in_bytes']
    used = last.gauges['etcd_mvcc_db_total_size_in_use_in_bytes']
    quota = last.gauges['etcd_server_quota_backend_bytes']
    disk, delayed = [], 0
    for name, key in [('日志同步', WAL), ('数据库提交', BACKEND)]:
        count = delta[key + '_count']
        over = count - delta[key + BUCKET]
        if over < 0:
            raise ValueError('inconsistent bucket delta')
        delayed += over
        disk.append(f'{name} {count} 次，其中 {over} 次超过 128 ms')
    leader = last.gauges['etcd_server_has_leader']
    status = 'ok'
    if (
        not committed
        or failed
        or slow
        or retries
        or changes
        or delayed
        or not first.gauges['etcd_server_has_leader']
    ):
        status = 'warn'
    if not leader or allocated >= quota:
        status = 'fail'
    return Result(
        'etcd.interval',
        'etcd 计数变化',
        status,
        f'{seconds:.1f} 秒提交 {committed} 次，失败 {failed} 次，应用慢 {slow} 次，'
        f'读索引慢 {retries} 次，主节点变化 {changes} 次。'
        + '，'.join(disk)
        + f'。采样结束时{"有" if leader else "无"}主节点，待提交 {queue}，库大小占配额 {allocated / quota:.1%}'
        + f'，已分配 {allocated / 1024**2:.1f} MiB，实际使用 {used / 1024**2:.1f} MiB',
    )


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    read: Callable[[], Snapshot]
    report: Callable[[Snapshot, Snapshot], Result]


def collect(kube, node, seconds, *, disk=False):
    """Yield independent counter reports, returning the validated local etcd window for the log pass."""
    if not 10 <= seconds <= 600:
        raise ValueError('unsupported interval')
    if socket.gethostname() != node:
        yield Result('control.interval', '控制面采样', 'warn', f'只在 {node} 直连本机指标，未采样')
        return
    activity = Activity()
    sources = (
        Source('etcd.interval', 'etcd 计数变化', local_metrics, etcd_changes),
        Source(
            'control.requests', 'API 请求变化', lambda: parse(kube.raw('/metrics'), api=True),
            partial(api_changes, activity=activity),
        ),
    )
    ready = []
    for source in sources:
        try:
            ready.append((source, source.read()))
        except Exception:
            yield Result(source.key, source.label, 'warn', '首轮读取失败，核对本机指标、读取权限和格式')
    disk_results = []
    if ready and disk:
        from . import disk_window
        disk_results = list(disk_window.collect(seconds))
    elif ready:
        time.sleep(seconds)
    interval = None
    for source, earlier in ready:
        try:
            later = source.read()
            result = source.report(earlier, later)
            if source.key == 'etcd.interval':
                # Use the actual two etcd observations, not the requested
                # sleep duration, API timing or a later log-fetch time.
                key = 'etcd_server_slow_apply_total'
                interval = Interval(earlier.captured, later.captured, later.when - earlier.when,
                                    later.counts[key] - earlier.counts[key])
            yield result
            if source.key == 'control.requests':
                yield from activity.results()
                yield from control_latency.results(earlier.latency, later.latency)
        except Exception:
            yield Result(source.key, source.label, 'warn', '未计算差值，检查服务重启、计数变化和指标完整性')
    yield from disk_results
    return interval
