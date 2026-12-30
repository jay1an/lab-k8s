"""Checks executed on control-01 without sudo. No backup contents or keys."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time

from . import Result, age_seconds, check, observe
from .coder_access import reader
from .filesystems import Space
from .hosts import CONTROL_NODE
import operator_site
import paper_receiver

NAS = Path('/mnt/nas')
SGT = timezone(timedelta(hours=8))
TIMERS = ('lab-edge-send', 'lab-etcd-backup', 'lab-library-r45',
          'lab-paper-receiver', 'lab-paper-receiver-audit', 'lab-paper-v2', 'lab-paper-v2-audit',
          'research-archive-watch', 'research-archive-backup', 'research-archive-security',
          'research-archive-verify')
ALWAYS = ('lab-portal-gateway', 'tailscaled', 'cron')
OLD_PLACEMENT = 'lab-storage-observer-longhorn.service'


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


def retired_observer(unit):
    """The Runtime leader reports locations. A retrying host process is separate."""
    key, title = 'old_placement', '01 旧个人盘上报服务'
    load, state, active = (unit.get(k) for k in ('LoadState', 'UnitFileState', 'ActiveState'))
    if active == 'inactive' and (
        load == 'not-found' or (load, state) in {('loaded', 'disabled'), ('masked', 'masked')}
    ):
        return Result(key, title, 'ok', '已停用或未安装')
    if active in ('active', 'activating', 'reloading') or state in ('enabled', 'enabled-runtime'):
        detail = '确认个人盘副本位置持续更新后，由 01 管理员停用 ' + OLD_PLACEMENT
    else:
        detail = '核对停用状态 ' + OLD_PLACEMENT
    return Result(key, title, 'warn', detail)


def timers():
    names = [s + '.service' for s in ALWAYS + TIMERS] + [s + '.timer' for s in TIMERS] + [OLD_PLACEMENT]
    settings = run('systemctl', 'show', '--no-pager',
                   '--property=Id,UnitFileState,ActiveState,Result,LoadState,ExecMainStatus', *names)
    units = {}
    for block in settings.split('\n\n'):
        row = dict(line.split('=', 1) for line in block.splitlines())
        units[row['Id']] = row
    yield from unit_checks(units)
    yield retired_observer(units.get(OLD_PLACEMENT, {}))


def disk(folder, key, label):
    if Path(folder) == Path('/data') and (
        os.path.islink(folder) or not os.path.ismount(folder) or os.stat(folder).st_dev == os.stat('/').st_dev
    ):
        return Result(key, label, 'fail', '01 的 /data 并非独立挂载，请暂停构建并检查挂载')
    _, used, free = shutil.disk_usage(folder)
    stats = os.statvfs(folder)
    return Space(used + free, free, stats.f_files, stats.f_favail).result(key, label)


def local_disks():
    for folder, key, label in [('/', 'root', '01 系统盘'), ('/data', 'data', '01 数据盘')]:
        yield from observe(key, label, lambda: (disk(folder, key, label),), '检查 01 挂载及文件系统余量')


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


def traffic():
    from r75.traffic import summary
    data = summary()
    yield check('traffic', '工作区流量采样', data['fresh'] and data['sampled'] == data['running'],
                f"已采样 {data['sampled']} 个工作区，含内网流量",
                '计数缺失或过期，请检查 labctl.py traffic 和定时任务', warning=True)
    space = data['space']
    if data['fresh'] and data['running']:
        expected = space.get('expected')
        coverage = f"已采样 {space['homes']}" + (f"/{expected}" if expected is not None else '') + " 块"
        issues = []
        if not space['homes'] or (expected is not None and space['homes'] != expected):
            issues.append("部分个人盘未采到，请检查工作区挂载和节点统计")
        if space['low_bytes'] or space['low_inodes']:
            issues.append(f"余量低于 5% 的个人盘，容量 {space['low_bytes']} 块，文件索引 {space['low_inodes']} 块")
        yield check('home_space', '运行中个人盘余量', not issues,
                    coverage + "，容量和文件索引余量均至少 5%",
                    '，'.join([coverage, *issues]), warning=True)


def student_queue():
    from r71.versions import CURRENT, STUDENT_OPERATOR, STUDENT_INVENTORY
    from r79 import consumer
    service = consumer.installed(consumer.read_cron())
    if service != (STUDENT_OPERATOR, STUDENT_INVENTORY):
        yield Result('student_queue', '学生权限同步', 'fail', '后台服务未启用或版本不匹配')
        return
    try:
        consumer.check_receipt(STUDENT_OPERATOR, CURRENT.controller.digest)
    except (ValueError, RuntimeError, OSError):
        yield Result('student_queue', '学生权限同步', 'fail', '请检查账号后台与 Runtime 的网盘兼容回执')
        return
    # A recent heartbeat alone may predate a local path or permission change.
    # Use the worker's own checks without reading any credential contents.
    try:
        operator_site.read(operator_site.local_user(), Path(__file__).resolve().parents[3])
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        yield Result('student_queue', '学生权限同步', 'fail',
                     '请检查 operator_site.py 的本地路径和权限，维护程序及其上级目录不可使用链接')
        return
    try:
        phase = consumer.status(STUDENT_OPERATOR)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        yield Result('student_queue', '学生权限同步', 'fail',
                     '后台执行失败或状态已过期，请检查 r79/consumer.py verify 和最近一轮执行记录')
        return
    yield check('student_queue', '学生权限同步', phase != 'deferred',
                '正在处理账号请求' if phase == 'running' else '最近一次检查正常',
                '有账号尚未同步完成，请在账号管理中查看原因', warning=True)


def mounted_space():
    from r75 import disk_projection, disk_release, traffic
    config = disk_projection.read(traffic.query)
    sampled, expected, low = disk_release.summary(config, int(time.time()))
    text = f'已采样 {sampled}/{expected} 块已挂载的个人盘和实验盘'
    if low:
        text += f'，其中 {low} 块空间或文件索引余量低于 5%'
    yield check('mounted_space', '个人盘与实验盘用量', sampled == expected and not low,
                text, text + '，请复核采样和盘内余量', warning=True)


def paper_version():
    code = paper_receiver.installed(paper_receiver.HOME, 0)
    pin = paper_receiver.digest(code[paper_receiver.MODULE])
    yield check('paper_receiver', '论文接收程序', pin == paper_receiver.NEW,
                f'{pin[:12]}，接收程序和回退副本均已核对',
                f'正在使用回退版 {pin[:12]}，目标版本 {paper_receiver.NEW[:12]}，请核对维护记录',
                warning=True)


def local():
    if socket.gethostname().split('.')[0] != CONTROL_NODE:
        yield Result('host', '01 本机检查', 'warn', '当前不在 01，未检查定时任务、磁盘和备份记录')
        return
    yield from local_disks()
    yield from observe('system', '01 服务', timers, '请检查本机 systemd 服务')
    yield from observe('paper_receiver', '论文接收程序', paper_version, '检查接收程序版本、属主和回退文件')
    yield from reader()
    yield from observe('student_queue', '学生权限同步', student_queue,
                       '请检查 r79/consumer.py verify 和最近一次运行状态')
    yield from observe('traffic', '工作区流量采样', traffic, '请检查流量采样任务')
    yield from observe('mounted_space', '个人盘与实验盘用量', mounted_space, '请检查每分钟采样任务和用量配置')
    yield from observe('backup', 'NAS 备份时间', snapshots, '请核对挂载和目录读取权限')
