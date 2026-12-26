"""Match existing 01 disk samples with slow syncs and delayed etcd operations."""

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import csv
import math
import os
from pathlib import Path
import socket
from statistics import median
import subprocess

from . import Result


@dataclass(frozen=True)
class Sample:
    end: datetime
    seconds: int
    write: float
    wait: float
    read: float | None = None

    @property
    def start(self):
        return self.end - timedelta(seconds=self.seconds)


def device():
    # 01 uses a partition. Resolve its parent drive instead of assuming an
    # NVMe number or measuring the separate disk used by temporary builds.
    dev = Path('/var/lib/etcd').stat().st_dev
    block = Path(f'/sys/dev/block/{os.major(dev)}:{os.minor(dev)}').resolve(strict=True)
    return block.parent.name if (block / 'partition').is_file() else block.name


def samples(text, node, drive):
    for row in csv.DictReader(text.splitlines(), delimiter=';'):
        if row.get('# hostname') != node or row.get('DEV') != drive:
            continue
        try:
            end = datetime.strptime(row['timestamp'], '%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc)
            seconds, write, wait = int(row['interval']), float(row['wkB/s']), float(row['await'])
        except (KeyError, ValueError, TypeError):
            continue
        if 0 < seconds <= 86400 and all(math.isfinite(v) and v >= 0 for v in (write, wait)):
            # A missing or invalid read rate must not suppress a valid write sample.
            try:
                read = float(row.get('rkB/s'))
            except (ValueError, TypeError):
                read = None
            if read is not None:
                read = read / 1024 if math.isfinite(read) and read >= 0 else None
            yield Sample(end, seconds, write / 1024, wait, read)


def history(node, drive, first, now):
    for day in {first.astimezone(timezone.utc).date(), now.astimezone(timezone.utc).date()}:
        path = Path('/var/log/sysstat') / day.strftime('sa%d')
        if not path.is_file():
            continue
        text = subprocess.check_output(
            ['sadf', '-d', str(path), '--', '-d', '-p'],
            env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'TZ': 'UTC'},
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=8,
        )
        for sample in samples(text, node, drive):
            if first <= sample.start and sample.end <= now:
                yield sample


def _rate(value):
    return '<0.01 MiB/s' if 0 < value < 0.005 else f'{value:.2f} MiB/s'


def group(rows):
    write = median(row.write for row in rows)
    wait = median(row.wait for row in rows)
    reads = [row.read for row in rows if row.read is not None]
    read = f'读取 {_rate(median(reads))}' if len(reads) == len(rows) else '读取速率缺失'
    return f'{len(rows)} 段，写入 {_rate(write)}，等待 {wait:.3f} ms，{read}'


def _match(by_end, ends, stamp):
    i = bisect_left(ends, stamp)
    if i < len(ends) and by_end[ends[i]].start < stamp:
        return ends[i]
    return None


def _cohorts(by_end, ends, events, label, unit):
    # sadf timestamps are interval ends. At a boundary, assign each event
    # once to the ending interval. Never bridge a missing sample or reboot.
    totals = Counter(_match(by_end, ends, stamp) for stamp in events)
    totals.pop(None, None)
    matched = sum(totals.values())
    parts = [f'{label}匹配 {matched}/{len(events)} {unit}']
    affected = [by_end[t] for t in totals]
    other = [row for t, row in by_end.items() if t not in totals]
    if affected:
        parts.append(f'有{label}的 ' + group(affected))
    if other:
        parts.append(f'未记录{label}的 ' + group(other))
    return matched == len(events), '。'.join(parts)


def compare(rows, events, drive, *, apply_times=(), slowest=None):
    by_end = {row.end: row for row in rows}
    ends = sorted(by_end)
    if not ends:
        return 'warn', '缺少对应该时间段的磁盘记录，请核对 01 的 sysstat 和挂载位置'
    typical = median(row.seconds for row in by_end.values())
    parts = [f'{drive} 每段约 {typical:.0f} 秒，以下取分段中位数']
    complete = True
    for stamps, label, unit in ((events, '慢同步', '次'), (apply_times, '应用请求延迟', '条')):
        if stamps:
            matched, text = _cohorts(by_end, ends, stamps, label, unit)
            complete = complete and matched
            parts.append(text)
        else:
            parts.append('日志未记录' + label)
    if not events and not apply_times:
        parts.append(group(by_end.values()))
    if slowest is not None:
        end = _match(by_end, ends, slowest)
        if end is None:
            parts.append('最慢应用请求缺少对应分段')
        else:
            finish = end.astimezone(timezone(timedelta(hours=8)))
            parts.append(f'最慢应用请求落在截至 {finish:%m-%d %H:%M:%S} UTC+8 的 ' + group([by_end[end]]))
    parts.append('时间重叠不能确定原因')
    return ('ok' if complete else 'warn'), '。'.join(parts)


def summary(node, first, now, events, *, apply_times=(), slowest=None):
    if socket.gethostname() != node:
        status, detail = 'warn', f'请在 {node} 执行磁盘对照，其他主机的采样无效'
    else:
        try:
            drive = device()
            status, detail = compare(
                history(node, drive, first, now), events, drive, apply_times=apply_times, slowest=slowest
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            status, detail = 'warn', '无法读取磁盘统计，请核对 01 的 etcd 挂载位置、sadf 和读取权限'
    return Result('etcd.disk', '磁盘采样对照', status, detail)
