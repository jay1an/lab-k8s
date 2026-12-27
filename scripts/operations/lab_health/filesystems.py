"""Remaining space on servers and the filesystems supporting the service databases.

The kubelet can report the same filesystem for several local volumes. Never
add these counters or present them as the size of an individual database.
"""

from dataclasses import dataclass
import json

from compute_fleet import COMPUTE
from . import Result, age_seconds, observe
from .hosts import SERVICE_NODE

GIB = 1 << 30
# Inventory is limited to the server volumes in the two stateful workloads.
MOUNTS = {
    ('lab-candidate-r8', 'postgres-0', 'data'): ('candidate-pg-data-02', '平台数据库'),
    ('lab-candidate-r8', 'postgres-0', 'backups'): ('candidate-pg-backups-02', '平台库备份目录'),
    ('lab-cloud', 'cloud-0', 'db'): ('lab-cloud-db-state-02', '网盘数据库'),
    ('lab-cloud', 'cloud-0', 'html'): ('lab-cloud-app-state-02', '网盘应用'),
}


@dataclass(frozen=True)
class Space:
    size: int
    free: int
    files: int
    free_files: int

    def __post_init__(self):
        if not all(type(v) is int for v in (self.size, self.free, self.files, self.free_files)):
            raise ValueError('invalid filesystem counters')
        if not (
            self.size > 0
            and 0 <= self.free <= self.size
            and self.files > 0
            and 0 <= self.free_files <= self.files
        ):
            raise ValueError('inconsistent filesystem counters')

    @property
    def used_percent(self):
        # df rounds used space up. Calculate without floating-point rounding.
        return 100 - 100 * self.free // self.size

    @property
    def inode_percent(self):
        return 100 * self.free_files // self.files

    @property
    def status(self):
        if self.used_percent >= 90 or self.free <= 10 * GIB or self.inode_percent < 5:
            return 'fail'
        if self.used_percent >= 80 or self.free <= 20 * GIB or self.inode_percent < 10:
            return 'warn'
        return 'ok'

    def result(self, key, label):
        detail = f'已用 {self.used_percent}%，可用 {self.free // GIB} GiB，文件索引剩余 {self.inode_percent}%'
        if self.status != 'ok':
            detail += '，按值班手册核查增长来源'
        return Result(key, label, self.status, detail)


def reading(stats, *, volume=False):
    # Kubelet volume statistics update less often than root filesystem statistics.
    if age_seconds(stats.get('time')) > (180 if volume else 90):
        raise ValueError('missing or expired sample')
    free = stats['availableBytes']
    capacity = stats['capacityBytes']
    if type(free) is not int or type(capacity) is not int or not 0 <= free <= capacity:
        raise ValueError('invalid free space')
    if not volume:
        used = stats['usedBytes']
        if type(used) is not int or not 0 <= used <= capacity - free:
            raise ValueError('invalid used space')
        # Exclude reserved blocks, consistent with the operator's local df.
        capacity = used + free
    return Space(capacity, free, stats['inodes'], stats['inodesFree'])


def service_mounts(pods):
    # Report missing or ambiguous readings without hiding low space elsewhere.
    found = {key: [] for key in MOUNTS}
    for pod in pods:
        ref = pod.get('podRef') or {}
        ns, name = ref.get('namespace'), ref.get('name')
        for volume in pod.get('volume') or ():
            key = ns, name, volume.get('name')
            if key in found:
                found[key].append(volume)

    issues, spare = [], []
    status = 'ok'
    for key, (claim, label) in MOUNTS.items():
        try:
            (volume,) = found[key]
            pvc = volume['pvcRef']
            if pvc['name'] != claim or pvc['namespace'] != key[0]:
                raise ValueError('unexpected volume identity')
            space = reading(volume, volume=True)
        except (ValueError, TypeError, KeyError):
            issues.append(label + ' 请核对挂载和最近 3 分钟的统计')
            status = 'fail'
            continue
        spare.append(space.free // GIB)
        if space.status != 'ok':
            issues.append(
                f'{label} 空间剩余 {100 - space.used_percent}%（{space.free // GIB} GiB），文件索引剩余 {space.inode_percent}%'
            )
            if status != 'fail':
                status = space.status
    detail = '，'.join(issues) if issues else f'{len(spare)} 个目录所在文件系统均至少可用 {min(spare)} GiB'
    return Result('service_filesystems', '02 服务目录余量', status, detail)


def inspect(kube, name):
    # Summary also contains pod stats. Slice in memory and never report or persist the raw response.
    body = json.loads(kube.raw('/api/v1/nodes/' + name + '/proxy/stats/summary'))
    node = body['node']
    if node['nodeName'] != name:
        raise ValueError('unexpected node identity')
    yield reading(node['fs']).result('node_fs_' + name, name + ' 系统盘')
    if name == SERVICE_NODE:
        yield from observe(
            'service_filesystems',
            '02 服务目录余量',
            lambda: (service_mounts(body['pods']),),
            '核对平台库和网盘的卷挂载与最近 3 分钟的统计',
        )


def remote(kube):
    for name in (SERVICE_NODE, *sorted(COMPUTE)):
        yield from observe(
            'node_fs_' + name,
            name + ' 系统盘',
            lambda: inspect(kube, name),
            '核对节点和最近 90 秒的文件系统统计',
        )
