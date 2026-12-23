"""Checks executed on control-01 without sudo. No backup contents or keys."""
from datetime import datetime, timedelta, timezone
from math import ceil
from pathlib import Path
import shutil
import socket
import subprocess

from . import Result, age_seconds, check, observe
from .coder_access import reader

NAS = Path('/mnt/nas')
SGT = timezone(timedelta(hours=8))
TIMERS = ('lab-edge-send', 'lab-etcd-backup', 'lab-library-r45',
          'lab-paper-receiver', 'lab-paper-receiver-audit', 'lab-paper-v2', 'lab-paper-v2-audit',
          'research-archive-watch', 'research-archive-backup', 'research-archive-security',
          'research-archive-verify')
ALWAYS = ('lab-portal-gateway', 'tailscaled', 'cron')


def run(*args):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8,
                          check=True, text=True).stdout.strip()


def unit_checks(units):
    def healthy(unit, resident):
        data = units.get(unit, {})
        if data.get('LoadState') != 'loaded' or data.get('Result') != 'success':
            return False
        if resident:
            return data.get('ActiveState') == 'active' and data.get('UnitFileState') == 'enabled'
        return data.get('ActiveState') in {'inactive', 'active', 'activating'} and data.get('ExecMainStatus') == '0'

    failed = [key for key in ALWAYS if not healthy(key + '.service', True)]
    yield check('daemon', '01 常驻服务', not failed, '兼容网关、Tailscale 和 cron 正常', '检查 ' + ', '.join(failed))
    broken = [key for key in TIMERS if not (healthy(key + '.timer', True) and healthy(key + '.service', False))]
    yield check('timers', '01 定时服务', not broken, f'{len(TIMERS)} 组已启用，服务状态正常',
                '核对定时器和对应服务 ' + ', '.join(broken))


def timers():
    names = [s + '.service' for s in ALWAYS + TIMERS] + [s + '.timer' for s in TIMERS]
    settings = run('systemctl', 'show', '--no-pager',
                   '--property=Id,UnitFileState,ActiveState,Result,LoadState,ExecMainStatus', *names)
    units = {}
    for block in settings.split('\n\n'):
        row = dict(line.split('=', 1) for line in block.splitlines())
        units[row['Id']] = row
    yield from unit_checks(units)


def disk(folder, key, label):
    _, used, free = shutil.disk_usage(folder)
    # Compare with space available to normal users, as reported by df.
    percent = ceil(used * 100 / (used + free))
    detail = f'已用 {percent}%，可用 {free // (1 << 30)} GiB'
    return check(key, label, percent < 80 and free > (20 << 30), detail,
                 detail + '，按维护手册核查增长来源', warning=percent < 90 and free > (10 << 30))


def last_marker(path, cloud):
    latest = None
    for item in path.iterdir():
        if item.is_symlink() or (cloud and not item.is_dir()):
            continue
        marker = item / 'manifest.aes' if cloud else item
        if marker.is_symlink() or marker.suffix != '.aes' or not marker.is_file():
            continue
        raw = item.name if cloud else item.stem
        if len(raw) != 21 or marker.stat().st_size == 0:
            continue
        try:
            stamp = datetime.strptime(raw, '%Y%m%dT%H%M%S%f').replace(tzinfo=SGT)
        except ValueError:
            continue
        if latest is None or stamp > latest:
            latest = stamp
    return latest


def snapshots():
    if run('findmnt', '-n', '-T', str(NAS), '-o', 'SOURCE,FSTYPE').split() != ['192.168.1.201:/nas', 'nfs4']:
        yield Result('nas', 'NAS', 'fail', '检查 01 的 /mnt/nas 来源和挂载，暂停依赖 NAS 的发布')
        return
    yield disk(NAS, 'nas', 'NAS')
    base = NAS / 'platform-backup'
    for key, name, hours in [('pg', '平台三库', 7), ('etcd', 'etcd', 26), ('cloud-live', '网盘', 27)]:
        folder = base / f'lab-{key}-v1'
        latest = None
        if folder.resolve() == folder and folder.is_dir():
            latest = last_marker(folder, key == 'cloud-live')
        label = name + (' 备份时间' if name.isascii() else '备份时间')
        valid = latest and age_seconds(latest.isoformat()) < hours * 3600
        yield check('snapshot_' + key, label, valid,
                    latest.strftime('%m-%d %H:%M UTC+8') if latest else '',
                    f'缺记录或超过 {hours} 小时，请检查最近一次备份日志')


def local():
    if socket.gethostname().split('.')[0] != 'lab-control-01':
        yield Result('host', '01 本机检查', 'warn', '当前不在 01，未检查定时任务、磁盘和备份记录')
        return
    yield disk('/', 'root', '01 系统盘')
    yield disk('/data', 'data', '01 数据盘')
    yield from observe('system', '01 服务', timers, '请检查本机 systemd 服务')
    yield from reader()
    yield from observe('backup', 'NAS 备份时间', snapshots, '请核对挂载和目录读取权限')
