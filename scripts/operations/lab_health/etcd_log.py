"""Expose only aggregate event counts, numeric sizes, durations and timestamps."""

import json
import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import Result

WINDOW = 3600
LOG_LIMIT = 20000
LOCAL = timezone(timedelta(hours=8))
GRPC_WARNING = re.compile(r'^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d(?:\.\d+)?\s+WARNING:\s+\[core\]\s')


# Go duration strings use an optional hour/minute part for long pauses.
DURATION = re.compile(r'(?:(\d+)h)?(?:(\d+)m)?(\d+(?:\.\d+)?)(s|ms|µs|us|μs|ns)')
MILLISECONDS = {'s': 1000, 'ms': 1, 'µs': 0.001, 'us': 0.001, 'μs': 0.001, 'ns': 0.000001}


def duration_ms(text):
    if not isinstance(text, str) or len(text) > 48:
        return None
    match = DURATION.fullmatch(text)
    if not match:
        return None
    hours, minutes, value, unit = match.groups()
    if (hours or minutes) and unit != 's':
        return None
    ms = int(hours or 0) * 3600000 + int(minutes or 0) * 60000 + float(value) * MILLISECONDS[unit]
    return ms if ms <= (2**63 - 1) / 1_000_000 else None


@dataclass
class Delays:
    """Keep counts and times only. A quiet log can end long before the check."""

    total: int = 0
    recent: int = 0
    latest: datetime | None = None
    latest_duration: float | None = None
    measured: int = 0
    longest: float | None = None
    longest_at: datetime | None = None
    recent_longest: float | None = None

    def add(self, stamp, cutoff, duration=None):
        self.total += 1
        if duration is not None:
            self.measured += 1
            if self.longest is None or duration > self.longest:
                self.longest, self.longest_at = duration, stamp
        if stamp >= cutoff:
            self.recent += 1
            if duration is not None:
                self.recent_longest = max(self.recent_longest or 0, duration)
        if self.latest is None or stamp > self.latest:
            self.latest = stamp
            self.latest_duration = duration

    def durations(self):
        parts = []
        if self.longest is not None:
            parts.append(f'最慢 {self.longest:.0f} ms')
        if self.recent_longest is not None and self.total > self.recent:
            parts.append(f'近一小时最慢 {self.recent_longest:.0f} ms')
        if self.measured < self.total:
            parts.append('部分耗时无法解析')
        return ''.join('，' + part for part in parts)

    def timing(self):
        if self.latest is None:
            return ''
        latest = self.latest.astimezone(LOCAL).strftime('%m-%d %H:%M:%S')
        took = f'，耗时 {self.latest_duration:.0f} ms' if self.latest_duration is not None else ''
        return f'（近一小时 {self.recent} 次，最近 {latest} UTC+8{took}）'


def _timestamp(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('missing time zone')
    return stamp


# The range bounds distinguish a cluster-wide configuration page from a
# namespaced list or an individual object. Never collect object names, values,
# selectors or caller identities. Unrecognized formats still count as delays.
CONFIG_LIST = re.compile(r'^key:\s*"/registry/configmaps/"\s+range_end:\s*"/registry/configmaps0"(?=\s|$)')
PAGE_SIZE = re.compile(r'range_response_count:\s*([0-9]{1,10})\s+size:\s*([0-9]{1,12})')


@dataclass(frozen=True)
class RangeRead:
    config_list: bool
    page: tuple[int, int] | None = None  # bytes, objects from the same response


def _read(row):
    if row.get('msg') != 'apply request took too long' or row.get('prefix') not in (
        'read-only range',
        'read-only range ',
    ):
        return None
    request = row.get('request')
    if not isinstance(request, str) or len(request) > 1024 or not CONFIG_LIST.match(request):
        return RangeRead(False)
    response = row.get('response')
    if isinstance(response, str) and len(response) <= 96 and (match := PAGE_SIZE.fullmatch(response.strip())):
        return RangeRead(True, (int(match[2]), int(match[1])))
    return RangeRead(True)


def _read_summary(reads):
    if not reads:
        return ''
    text = f'。其中只读范围查询 {len(reads)} 次'
    pages = [(stamp, read.page) for stamp, read in reads if read.config_list]
    if pages:
        text += f'，跨命名空间列举 ConfigMap {len(pages)} 次'
        measured = [page for _, page in pages if page is not None]
        if measured:
            size, count = max(measured)
            scope = f'{len(measured)} 次可核对，' if len(measured) < len(pages) else ''
            text += f'（{scope}最大响应 {size / 1024**2:.1f} MiB，{count} 项）'
        # The maximum can predate a cleanup. Never present an older parseable
        # page as the latest one, or pick an arbitrary order for tied records.
        last = max(stamp for stamp, _ in pages)
        latest = {page for stamp, page in pages if stamp == last}
        text += f'。最近的全局慢读 {last.astimezone(LOCAL):%m-%d %H:%M:%S} UTC+8'
        if len(latest) != 1 or None in latest:
            text += '，无法确定单次响应大小'
        elif max(measured) not in latest:
            size, count = latest.pop()
            text += f'，响应 {size / 1024**2:.1f} MiB，{count} 项'
        elif len(pages) > 1:
            text += '，与已记录的最大响应相同'
    return text


def _event(raw):
    """Do not return request or response text to the reporting layer."""
    line = raw.lstrip()
    if not line.startswith('{'):
        prefix, _, line = line.partition(' ')
        container_time = _timestamp(prefix)
        if GRPC_WARNING.match(line) and 'grpc:' in line and 'connection error' in line:
            return container_time, 'grpc connection warning', None, None
    row = json.loads(line)
    return _timestamp(row['ts']), row['msg'], row.get('took'), _read(row)


def _overlaps(stamps, windows):
    # A window is active when more intervals have opened than closed.
    # Include both endpoints and count overlapping windows only once.
    starts = sorted(start for start, _ in windows)
    ends = sorted(end for _, end in windows)
    return sum(bisect_right(starts, t) > bisect_left(ends, t) for t in stamps)


def _apply_timing(recent, windows):
    """Count exact log timestamps within measured compactions, not outages."""
    if not recent:
        return ''
    seconds = len({stamp.replace(microsecond=0) for stamp in recent})
    text = f'。近一小时的 {len(recent)} 条延迟记录分布在 {seconds} 个时点（按秒统计）'
    if windows:
        matched = _overlaps(recent, windows)
        text += f'，其中 {matched} 条与定期压缩时段重叠'
    return text


def _compaction_timing(windows, malformed):
    """Report the last and longest completed operations by timestamp, not by log order."""

    def describe(window):
        start, end = window
        ms = (end - start).total_seconds() * 1000
        return f'{end.astimezone(LOCAL):%H:%M:%S} 用时 {ms:.0f} ms'

    parts = []
    if windows:
        latest = max(windows, key=lambda w: w[1])
        peak = max(windows, key=lambda w: w[1] - w[0])
        parts.append(f'近一小时 {len(windows)} 次定期压缩（UTC+8）')
        parts.append('最近 ' + describe(latest))
        if peak != latest:
            parts.append('最慢 ' + describe(peak))
    if malformed:
        parts.append(f'另有 {malformed} 条压缩耗时无法解析')
    return '。' + '，'.join(parts) if parts else ''


@dataclass(frozen=True)
class Interval:
    """Compare counts only. Log times are wall-clock times, counters use monotonic time."""

    start: datetime
    end: datetime
    seconds: float
    slow: int

    def report(self, events, compactions, *, partial):
        key, label = 'etcd.interval_log', '本次采样慢请求'
        elapsed = (self.end - self.start).total_seconds()
        if elapsed <= 0 or abs(elapsed - self.seconds) > 1:
            return Result(key, label, 'warn', '系统时间与采样时长不符，未对照日志')
        start, end = self.start.astimezone(LOCAL), self.end.astimezone(LOCAL)
        text = (f'{start:%m-%d %H:%M:%S} 至 {end:%m-%d %H:%M:%S} UTC+8，'
                f'计数增加 {self.slow} 次，日志记录 {len(events)} 条')
        measured = [(ms, stamp) for stamp, ms, _ in events if ms is not None]
        if measured:
            duration, stamp = max(measured)
            text += f'，最慢 {duration:.0f} ms（{stamp.astimezone(LOCAL):%H:%M:%S}）'
        text += _read_summary([(stamp, read) for stamp, _, read in events if read is not None])
        if events and compactions:
            count = _overlaps((stamp for stamp, _, _ in events), compactions)
            text += f'。与已记录定期压缩时段重叠 {count} 条'
        if len(measured) < len(events):
            text += '。部分耗时无法解析'
        if partial:
            text += '。日志不完整'
        if len(events) != self.slow:
            text += '。条数不一致，核对日志范围和采样边界'
        warn = partial or self.slow > 0 or bool(events)
        return Result(key, label, 'warn' if warn else 'ok', text)


def summary(lines, now=None, *, disk_node=None, interval=None):
    """Report timings and counts only. Never emit raw log lines or request fields."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=WINDOW)
    sync, retry, apply, transport = Delays(), Delays(), Delays(), Delays()
    sync_times, apply_times, compactions = [], [], []
    reads, sampled = [], []
    malformed_compactions = 0
    parsed = 0
    first = last = None
    for raw in lines:
        try:
            stamp, message, took, read = _event(raw)
            age = (now - stamp).total_seconds()
            if age < -5 or age > 86400:
                continue
        except (ValueError, KeyError, AttributeError, TypeError):
            continue
        parsed += 1
        first = min(first or stamp, stamp)
        last = max(last or stamp, stamp)
        if message == 'slow fdatasync':
            sync.add(stamp, cutoff, duration_ms(took))
            sync_times.append(stamp)
        elif message == 'waiting for ReadIndex response took too long, retrying':
            retry.add(stamp, cutoff)
        elif message == 'apply request took too long':
            duration = duration_ms(took)
            apply.add(stamp, cutoff, duration)
            if interval and interval.start < stamp <= interval.end:
                sampled.append((stamp, duration, read))
            apply_times.append(stamp)
            if read is not None:
                reads.append((stamp, read))
        elif message == 'finished scheduled compaction':
            elapsed = duration_ms(took)
            if stamp >= cutoff:
                if elapsed and 0 < elapsed <= 86_400_000:
                    compactions.append((stamp - timedelta(milliseconds=elapsed), stamp))
                else:
                    malformed_compactions += 1
        elif message == 'grpc connection warning':
            transport.add(stamp, cutoff)
    if not parsed:
        yield Result('etcd.sample', 'etcd 时间范围', 'warn', '当前日志没有可识别的时间记录')
        if interval:
            yield interval.report([], [], partial=True)
        return
    begin = first.astimezone(LOCAL).strftime('%m-%d %H:%M')
    end = last.astimezone(LOCAL).strftime('%m-%d %H:%M')
    span = f'{begin} 至 {end} UTC+8，近 24 小时内 {parsed} 条有效记录'
    if parsed < len(lines):
        span += f'，跳过 {len(lines) - parsed} 行格式或时间异常的记录'
    if len(lines) >= LOG_LIMIT:
        span += f'，只读取最近 {LOG_LIMIT} 行'
    if parsed == transport.total:
        span += '，缺少 etcd 结构化日志'
    partial = len(lines) >= LOG_LIMIT or parsed < len(lines) or parsed == transport.total
    yield Result('etcd.sample', 'etcd 样本', 'warn' if partial else 'ok', span)
    if interval:
        yield interval.report(sampled, compactions, partial=partial)
    yield Result(
        'etcd.sync',
        'etcd 写盘',
        'warn' if sync.total else 'ok',
        f'慢同步 {sync.total} 次' + sync.durations() + sync.timing(),
    )
    yield Result(
        'etcd.latency',
        'etcd 读写延迟',
        'warn' if retry.total or apply.total else 'ok',
        f'读索引超时重试 {retry.total} 次{retry.timing()}，'
        f'应用请求延迟 {apply.total} 次{apply.timing()}{apply.durations()}'
        + _read_summary(reads)
        + _apply_timing([t for t in apply_times if t >= cutoff], compactions)
        + _compaction_timing(compactions, malformed_compactions)
        + '。一次停顿可产生多条记录',
    )
    yield Result(
        'etcd.transport',
        'etcd 连接',
        'warn' if transport.total else 'ok',
        f'gRPC 连接告警 {transport.total} 条' + transport.timing(),
    )
    if disk_node:
        from . import disk

        yield disk.summary(
            disk_node, first, now, sync_times, apply_times=apply_times, slowest=apply.longest_at
        )
