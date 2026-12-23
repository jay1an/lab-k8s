"""Read-only prerequisites shared by the enrollment release and labctl.

This module must not import operator sessions, deployment code or live state.
Its inputs are ordinary Kubernetes GET results or test fixtures.
"""
from dataclasses import dataclass

COMPUTE = frozenset({'lab-t4-01', 'lab-t4-02'})
HOME_CLASS = 'lab-home-longhorn'
INDEX = 'lab-python-index'


@dataclass(frozen=True)
class Check:
    title: str
    ok: bool
    problem: str


def home_class(sc):
    return Check('个人盘存储类', sc.get('provisioner') == 'driver.longhorn.io'
                 and sc.get('volumeBindingMode') == 'Immediate'
                 and sc.get('allowVolumeExpansion') is True,
                 '核对 Longhorn、即时绑定和扩容设置')


def home_daily(job, cron):
    rule, schedule = job.get('spec', {}), cron.get('spec', {})
    return Check('个人盘日备分组', rule.get('task') == 'backup-force-create'
                 and rule.get('name') == rule.get('labels', {}).get('lab.example/purpose') == 'coder-home-daily'
                 and rule.get('groups') == ['coder-home'] and rule.get('retain') == 7
                 and rule.get('cron') == schedule.get('schedule') == '5 18 * * *'
                 and not schedule.get('suspend') and not schedule.get('timeZone')
                 and not any(obj.get('metadata', {}).get('deletionTimestamp') for obj in (job, cron)),
                 '检查 coder-home-daily 的日备分组、执行时间与保留点')


def initializer(nodes, image):
    ready = {
        n['metadata']['name'] for n in nodes
        if n['metadata'].get('labels', {}).get('lab.example/role') == 'compute'
        and not n['spec'].get('unschedulable')
        and image and '@sha256:' in image
        and any(image in entry.get('names', []) for entry in n['status'].get('images', []))
    }
    missing = sorted(COMPUTE - ready)
    # The node image list is bounded. Absence here needs operator verification.
    return Check('个人盘初始化镜像', not missing, '请在计算节点核对镜像缓存和调度状态 ' + ', '.join(missing))


def index_ready(slices):
    healthy = any(
        s['metadata'].get('labels', {}).get('kubernetes.io/service-name') == INDEX
        and any(p.get('port') == 8443 and p.get('protocol', 'TCP') == 'TCP' for p in s.get('ports', []))
        and any(ep.get('conditions', {}).get('ready') is True
                and not ep['conditions'].get('terminating') for ep in s.get('endpoints', []))
        for s in slices
    )
    return Check('Python 包源', healthy, '检查 lab-python-index 的 8443 服务和就绪端点')


def home_disks(nodes):
    """One eligible replica must fit the larger initial plan, including disk reservations."""
    for node in nodes:
        if node['metadata']['name'] not in COMPUTE or not node['spec'].get('allowScheduling'):
            continue
        for key, disk in (node['status'].get('diskStatus') or {}).items():
            config = node['spec']['disks'].get(key, {})
            good = {c['type'] for c in disk.get('conditions', []) if c.get('status') == 'True'}
            capacity = min(disk.get('storageAvailable', 0),
                           disk.get('storageMaximum', 0) - config.get('storageReserved', 0)
                           - disk.get('storageScheduled', 0))
            if (config.get('allowScheduling') and {'Ready', 'Schedulable'} <= good
                    and capacity >= 50 * 2**30):
                return Check('个人盘可调度容量', True, '')
    return Check('个人盘可调度容量', False, '核对 Longhorn 磁盘状态、已分配容量和 50 GiB 预留空间')
