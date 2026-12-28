"""Optional per-second device counters during a bounded control-plane check.

Read only sysfs for two known local filesystems. Whole-drive flush requests
can combine several fsyncs. Neither the waits nor the byte counts identify
which process issued them. See https://docs.kernel.org/block/stat.html
"""

from datetime import datetime
from pathlib import Path
import time
from typing import NamedTuple

from . import Result, disk
from .etcd_log import LOCAL


class Counters(NamedTuple):
    sectors_read: int
    writes: int
    sectors_written: int
    write_ms: int
    flushes: int
    flush_ms: int


def read(drive):
    fields = (Path('/sys/class/block') / drive / 'stat').read_text().split()
    if len(fields) < 17 or not all(v.isascii() and v.isdecimal() for v in fields):
        raise ValueError('unknown kernel disk counters')
    # Sector counts use 512-byte units regardless of the hardware sector size.
    return Counters(*(int(fields[i]) for i in (2, 4, 6, 7, 15, 16)))


def report(rows):
    read_peak = write_peak = 0
    writes, flushes = [], []
    for (t0, wall0, first), (t1, wall1, last) in zip(rows, rows[1:]):
        seconds = t1 - t0
        if seconds <= 0 or abs((wall1 - wall0) - seconds) > 1:
            raise ValueError('inconsistent sample time')
        change = Counters(*(b - a for a, b in zip(first, last)))
        if min(change) < 0:
            raise ValueError('device counters reset')
        read_peak = max(read_peak, change.sectors_read / (2048 * seconds))
        write_peak = max(write_peak, change.sectors_written / (2048 * seconds))
        if change.writes:
            writes.append((change.write_ms / change.writes, wall1, seconds, change.writes))
        if change.flushes:
            flushes.append((change.flush_ms / change.flushes, wall1, seconds, change.flushes))

    def peak(title, values):
        if not values:
            return f'无{title}完成记录'
        average, end, span, count = max(values)
        clock = datetime.fromtimestamp(end, LOCAL)
        return f'{title}平均耗时最高 {average:.2f} ms（截至 {clock:%H:%M:%S} 的 {span:.1f} 秒，{count} 次）'

    return (f'{len(rows) - 1} 段，分段峰值读 {read_peak:.2f}、写 {write_peak:.2f} MiB/s。'
            f'{peak("写入", writes)}，{peak("刷盘", flushes)}，UTC+8')


def _drive(path):
    if path == '/data' and not Path(path).is_mount():
        raise ValueError('missing build disk')
    return disk.device(path)


def collect(seconds):
    """Replace the existing sampling wait. One drive failing never masks the other."""
    locations = {'etcd': ('etcd 所在盘', '/var/lib/etcd'), 'build': ('构建盘', '/data')}
    drives = {}
    samples = {key: [] for key in locations}
    for key, (_, path) in locations.items():
        try:
            drive = _drive(path)
            if drive not in drives.values():
                drives[key] = drive
        except (OSError, ValueError):
            continue
    for tick in range(seconds + 1):
        if tick:
            time.sleep(1)
        for key, drive in list(drives.items()):
            try:
                samples[key].append((time.monotonic(), time.time(), read(drive)))
            except (OSError, ValueError):
                del drives[key]
    for key, (title, path) in locations.items():
        label = 'control.disk_' + key, title + '实时采样'
        try:
            if key not in drives or _drive(path) != drives[key]:
                raise ValueError('disk absent or changed')
            text = report(samples[key])
            yield Result(*label, 'ok', f'{drives[key]}，{text}')
        except (OSError, ValueError, OverflowError):
            yield Result(*label, 'warn', '未取得连续统计，检查本机挂载、设备计数和时钟')
