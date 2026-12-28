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


def device(directory='/var/lib/etcd'):
    # Resolve the parent of a partition. Whole-drive counters include
    # flush requests, and device numbers can change across boots.
    dev = Path(directory).stat().st_dev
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


def _local(stamp):
    return stamp.astimezone(timezone(timedelta(hours=8))).strftime('%m-%d %H:%M:%S')


def _locate(by_end, ends, stamp):
    # sadf intervals are (start, end]. The insertion point also identifies
    # the surrounding gap when no sample covers this event.
    i = bisect_left(ends, stamp)
    if i < len(ends) and by_end[ends[i]].start < stamp:
        return i, ends[i]
    return i, None


def _uncovered(by_end, ends, gaps, unit):
    # Bound the output even if individual samples are missing throughout the day.
    for i in sorted(gaps)[:3]:
        if i == 0:
            where = f'首段起点 {_local(by_end[ends[0]].start)} UTC+8 及此前'
        elif i == len(ends):
            where = f'末段结束 {_local(ends[-1])} UTC+8 之后'
        else:
            where = f'采样空档 {_local(ends[i-1])} 至 {_local(by_end[ends[i]].start)} UTC+8'
        yield f'{where}，有 {gaps[i]} {unit}未覆盖'
    if len(gaps) > 3:
        yield f'另有 {len(gaps) - 3} 处未覆盖'


def _cohorts(by_end, ends, events, label, unit):
    totals, gaps = Counter(), Counter()
    for stamp in events:
        index, end = _locate(by_end, ends, stamp)
        if end is None:
            gaps[index] += 1
        else:
            totals[end] += 1
    matched = sum(totals.values())
    parts = [f'{label}匹配 {matched}/{len(events)} {unit}']
    parts.extend(_uncovered(by_end, ends, gaps, unit))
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
        _, end = _locate(by_end, ends, slowest)
        if end is None:
            complete = False
            parts.append('最慢应用请求缺少对应分段')
        else:
            parts.append(f'最慢应用请求落在截至 {_local(end)} UTC+8 的 ' + group([by_end[end]]))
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
