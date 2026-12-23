"""Compare existing 01 disk samples with timestamps of slow etcd syncs."""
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
            yield Sample(end, seconds, write / 1024, wait)


def history(node, drive, first, now):
    for day in {first.astimezone(timezone.utc).date(), now.astimezone(timezone.utc).date()}:
        path = Path('/var/log/sysstat') / day.strftime('sa%d')
        if not path.is_file():
            continue
        text = subprocess.check_output(['sadf', '-d', str(path), '--', '-d', '-p'],
                                       env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'TZ': 'UTC'},
                                       text=True, stderr=subprocess.DEVNULL, timeout=8)
        for sample in samples(text, node, drive):
            if first <= sample.start and sample.end <= now:
                yield sample


def group(rows):
    write = median(row.write for row in rows)
    wait = median(row.wait for row in rows)
    return f'{len(rows)} 段，写入 {write:.2f} MiB/s，等待 {wait:.3f} ms'


def compare(rows, events, drive):
    # sadf timestamps are interval ends. At a boundary, assign the event
    # once to the ending interval. Never bridge a missing sample or reboot.
    by_end = {row.end: row for row in rows}
    ends = sorted(by_end)
    if not ends:
        return 'warn', '缺少对应该时间段的磁盘记录，请核对 01 的 sysstat 和挂载位置'
    totals = Counter()
    for stamp in events:
        i = bisect_left(ends, stamp)
        if i < len(ends) and by_end[ends[i]].start < stamp:
            totals[ends[i]] += 1
    matched = sum(totals.values())
    typical = median(row.seconds for row in by_end.values())
    coverage = f'慢同步匹配 {matched}/{len(events)} 次' if events else '日志未记录慢同步'
    parts = [f'{drive} 每段约 {typical:.0f} 秒，{coverage}，以下取分段中位数']
    affected = [by_end[t] for t in totals]
    other = [row for t, row in by_end.items() if t not in totals]
    if affected:
        parts.append('有慢同步的 ' + group(affected))
    if other:
        parts.append('未记录慢同步的 ' + group(other))
    parts.append('时间重叠不能确定具体写入来源')
    return ('ok' if matched == len(events) else 'warn'), '。'.join(parts)


def summary(node, first, now, events):
    if socket.gethostname() != node:
        status, detail = 'warn', f'请在 {node} 执行磁盘对照，其他主机的采样无效'
    else:
        try:
            drive = device()
            status, detail = compare(history(node, drive, first, now), events, drive)
        except (OSError, ValueError, subprocess.SubprocessError):
            status, detail = 'warn', '无法读取磁盘统计，请核对 01 的 etcd 挂载位置、sadf 和读取权限'
    return Result('etcd.disk', '磁盘采样对照', status, detail)
