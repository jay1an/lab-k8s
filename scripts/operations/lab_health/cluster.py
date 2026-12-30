"""Read-only checks for the lab context. The default doctor does not read pod logs."""
import json
from pathlib import Path
import subprocess

import policy_summary
import portal_mounts

from r71 import readiness
from recovery02 import readiness as pg
from r77 import mounts
from r79 import student_access
from r71.versions import CATALOG, CURRENT, CURRENT_STEP, ENROLL, FLAG, HARDWARE, MANAGED, WEB
from . import Result, age_seconds, check, observe
from .edge import PORTAL
from .storage import home_checks, storage
from .students import delivery
from .personal import personal
from .papers import export_status
from .gpu import history, inventory, telemetry
from .dav import certificates
from . import control, filesystems, network
from .hosts import CONTROL_NODE, SERVICE_NODE

SERVICES = {
    ('lab-portal-candidate', 'lab-portal-candidate'): SERVICE_NODE,
    ('lab-coder-official', 'coder'): SERVICE_NODE,
    ('lab-idp-candidate', 'keycloak'): SERVICE_NODE,
    ('lab-candidate-r8', 'postgres'): SERVICE_NODE,
    ('lab-cloud', 'cloud'): SERVICE_NODE,
    ('lab-policy', 'lab-policy'): SERVICE_NODE,
    ('lab-resources', 'lab-resources'): SERVICE_NODE,
    ('lab-home-wake', 'lab-home-wake'): SERVICE_NODE,
    ('lab-python-index', 'lab-python-index'): None,
    ('lab-runtime-system', 'lab-runtime'): CONTROL_NODE,
    ('lab-runtime-expiry-pilot', 'lab-runtime-expiry-pilot'): CONTROL_NODE,
    **{('lab-gpu-telemetry', 'gpu-collector-' + n): n for n in readiness.COMPUTE},
}
NS_RUNTIME = 'lab-runtime-system'


def command(*args):
    return subprocess.run(['kubectl', '--request-timeout=7s', *args],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, text=True, timeout=12).stdout


class Cluster:
    def __init__(self):
        config = command('config', 'view', '--minify', '-o',
                         'jsonpath={.current-context}{"\\t"}{.contexts[0].context.cluster}')
        self.context, cluster = config.split('\t')
        if cluster != 'lab-gpu-cloud':
            raise ValueError('different cluster')

    def get(self, *resource, output='json'):
        result = command('--context', self.context, 'get', *resource, '-o', output)
        return json.loads(result) if output == 'json' else result

    def table(self, *args):
        return command('--context', self.context, *args)

    def raw(self, path):
        return command('--context', self.context, 'get', '--raw', path)

    def _totals(self, name):
        # Only static queries from this package run under the pinned context.
        sql = Path(__file__).with_name(name).read_text(encoding='utf-8')
        return policy_summary.read(lambda *args: command('--context', self.context, *args), sql)

    def home_receipts(self):
        return self._totals('home_receipts.sql')

    def student_delivery(self):
        return self._totals('student_delivery.sql')

    def gpu_history(self):
        return self._totals('gpu_history.sql')

    def etcd_lines(self, limit):
        # Older gRPC warnings use local text timestamps without a time zone.
        # Ask the container runtime for a separate, unambiguous timestamp.
        return command('--context', self.context, '-n', 'kube-system', 'logs', 'etcd-' + control.NODE,
                       '--timestamps=true', '--since=24h', '--tail=' + str(limit)).splitlines()

    def rows(self, resource, fields, *scope):
        # Project only status and release metadata. Keep raw specs out of this process.
        fmt = 'jsonpath={range .items[*]}' + '{"\\t"}'.join('{' + f + '}' for f in fields) + '{"\\n"}{end}'
        return [line.split('\t') for line in self.get(resource, *(scope or ('-A',)), output=fmt).splitlines()]

    def get_init_image(self):
        path = '.spec.template.spec.containers[0].env[?(@.name=="LAB_HOME_INIT_IMAGE")].value'
        return self.get('deployment', 'lab-runtime', '-n', NS_RUNTIME, output='jsonpath={' + path + '}')


def nodes(items):
    table = {n['metadata']['name']: n for n in items}
    expected = {CONTROL_NODE, SERVICE_NODE} | readiness.COMPUTE
    unhealthy, sched = [], []
    for name in sorted(expected):
        row = table.get(name)
        if not row:
            unhealthy.append(name)
            continue
        conditions = {v['type']: v['status'] for v in row['status'].get('conditions', [])}
        if (conditions.get('Ready') != 'True' or
                any(conditions.get(k) != 'False' for k in ('DiskPressure', 'MemoryPressure', 'PIDPressure')) or
                conditions.get('NetworkUnavailable') == 'True'):
            unhealthy.append(name)
        if bool(row['spec'].get('unschedulable')) != (name == SERVICE_NODE):
            sched.append(name)
    yield check('nodes', '节点状态', not unhealthy, f'{len(expected)} 台就绪，无资源压力', '请检查 ' + ', '.join(unhealthy))
    yield check('scheduling', '调度状态', not sched, '02 保留给平台服务', '与布局不符，请核对 ' + ', '.join(sched))
    yield from observe('gpu_inventory', '计算节点清单', lambda: inventory(table), '请核对清单、型号和节点信息')


def workloads(rows):
    active = {(ns, name): (node, wanted, ready, updated, available, gen, seen)
              for ns, name, node, wanted, ready, updated, available, gen, seen in rows}
    failed = []
    for key, node in SERVICES.items():
        status = active.get(key)
        if status is None:
            failed.append(key[1])
            continue
        actual, wanted, ready, updated, available, gen, seen = status
        if (node and node != actual) or not (int(wanted) > 0 and wanted == ready == updated == available and gen == seen):
            failed.append(key[1])
    yield check('workloads', '平台服务', not failed, f'{len(SERVICES)} 项就绪', '核对副本和位置 ' + ', '.join(failed))


def database(kube, slices):
    """Check both the running container and its replacement without fetching Secret values."""
    ns = 'lab-candidate-r8'
    probe = '.spec.containers[?(@.name=="postgres")].readinessProbe'
    template = kube.get('statefulset', 'postgres', '-n', ns, output='jsonpath={.spec.template' + probe + '}')
    check_ready = r'{"\t"}{.status.containerStatuses[?(@.name=="postgres")].ready}'
    identity = r'{"\t"}{.metadata.uid}'
    active, ready, uid = kube.get('pod', 'postgres-0', '-n', ns,
                                  output='jsonpath={' + probe + '}' + check_ready + identity).split('\t')
    service = kube.get('service', 'postgres', '-n', ns)['spec']
    targets = [s for s in slices if s['metadata']['namespace'] == ns
               and s['metadata'].get('labels', {}).get('kubernetes.io/service-name') == 'postgres']
    try:
        serving = pg.endpoint_state(targets, uid) is True
    except ValueError:
        serving = False
    ok = (all(raw and json.loads(raw) == pg.PROBE for raw in (template, active))
          and ready == 'true' and pg.service_gates(service) and serving)
    yield check('platform_database', '平台数据库就绪检查', ok,
                '可写性探针已启用，5432 端点只指向当前就绪实例',
                '核对 postgres-0、就绪探针和服务端点，见平台数据库维护')


def services(kube):
    fields = ['.metadata.namespace', '.metadata.name', r'.spec.template.spec.nodeSelector.kubernetes\.io/hostname',
              '.spec.replicas', '.status.readyReplicas', '.status.updatedReplicas', '.status.availableReplicas',
              '.metadata.generation', '.status.observedGeneration']
    yield from workloads(kube.rows('deployments.apps,statefulsets.apps', fields))
    lease = kube.get('lease', 'lab-runtime', '-n', NS_RUNTIME)['spec']
    age = age_seconds(lease.get('renewTime'))
    yield check('controller', '工作区控制器', bool(lease.get('holderIdentity')) and age < min(30, lease['leaseDurationSeconds']),
                f'最近续约 {age:.0f} 秒前', '核对 lab-runtime 的主实例和租约')


def releases(kube):
    def deployment(ns, name, *fields):
        fmt = 'jsonpath=' + '{"\\t"}'.join('{' + f + '}' for f in fields)
        return kube.get('deployment', name, '-n', ns, output=fmt).split('\t')

    def flag(env):
        return f'.spec.template.spec.containers[0].env[?(@.name=="{env}")].value'

    digest = r'.spec.template.metadata.annotations.lab\.example/binary-sha256'
    control, managed, web = deployment(NS_RUNTIME, 'lab-runtime', digest, flag(MANAGED), flag(WEB))
    api, enroll, exchange, hardware, catalog = deployment(
        'lab-policy', 'lab-policy', digest, flag(ENROLL), flag(FLAG), flag(HARDWARE),
        '.spec.template.spec.volumes[*].configMap.name')
    # Inspect the already requested template. The HTML volume keeps the same
    # logical name during migration, including when only some sources changed.
    shell, = deployment('lab-portal-candidate', 'lab-portal-candidate', '.spec.template')
    try:
        portal = portal_mounts.layout(json.loads(shell))
        delivered = portal.active == PORTAL and (not portal.compressed or portal.compressed == portal.releases)
    except (KeyError, TypeError, ValueError):
        delivered = False
    matches = {
        '门户': delivered,
        '镜像目录': CATALOG in catalog.split(),
        'Policy': api == CURRENT.api.digest,
        'Runtime': control == CURRENT.controller.digest,
    }
    different = '、'.join(name for name, ok in matches.items() if not ok)
    yield check('versions', '线上版本', not different, '门户、镜像目录、Policy、Runtime 匹配',
                f'{different} 与本地目标版本不同，请核对正在进行的发布或回退')
    yield check('features', '开通与任务范围', managed == enroll == exchange == hardware == web == 'true',
                '学生开通、网盘任务、选卡和工作区网页访问已启用', '核对学生开通、网盘任务、选卡或工作区联网开关', warning=True)


def workspace_templates(kube):
    from workspace_release import verify
    count = verify(kube.table)
    yield Result('workspace_templates', '工作区模板', 'ok',
                 f'CPU 与 GPU 的版本、镜像和配置匹配，公共库挂载授权一致，涉及 {count} 人')


def member_setup(kube):
    # Only retrieve public settings and Secret reference names. Never read Secret data
    # or other container arguments during a routine health check.
    fields = '.spec.template.spec.containers[0]'
    flag = '--oidc-allow-signups=true'
    arg = fields + '.args[?(@=="'+flag+'")]'
    login = kube.get('deployment', 'coder', '-n', 'lab-coder-official', output='jsonpath={' + arg + '}')
    path = fields + '.env[?(@.name=="'+mounts.ENV+'")].value'
    mount = fields + '.volumeMounts[?(@.name=="'+mounts.ACCOUNT+'")].mountPath'
    token = fields + '.env[?(@.name=="'+student_access.ENV+'")].valueFrom.secretKeyRef'
    trial = fields + '.env[?(@.name=="'+student_access.PILOT_ENV+'")].name'
    output = 'jsonpath=' + '{"\\t"}'.join('{'+x+'}' for x in (path, mount, token+'.name', token+'.key'))
    policy = kube.get('deployment', 'lab-policy', '-n', 'lab-policy',
                      output=output+'{" pilot="}{'+trial+'}')
    expected = '\t'.join((mounts.ROOT, mounts.ROOT, student_access.SECRET, 'token pilot='))
    ok = login == flag and policy == expected
    yield check('members', '管理员建号配置', ok, '统一登录、账号服务和权限同步配置匹配',
                f'请核对 r77/directory.py verify 和 r71/backend.py verify {CURRENT_STEP}')


def capacity(kube):
    items = kube.get('nodes')['items']
    yield from nodes(items)
    total = sum(int(n['status'].get('allocatable', {}).get('nvidia.com/gpu', 0)) for n in items
                if n['metadata']['name'] in readiness.COMPUTE)
    rows = kube.rows('resourcequotas', ['.metadata.name', r'.status.used.requests\.nvidia\.com/gpu'])
    current = [amount for name, amount in rows if name == 'lab-runtime-budget']
    known = current and all(value.isdigit() for value in current)
    allocated = sum(map(int, current)) if known else -1
    yield check('gpu_usage', '工作区和任务用卡', 0 <= allocated <= total,
                f'命名空间配额计入 {allocated} 张，实时可申请量见门户', '核对资源配额上报和设备状态')
    cache = readiness.initializer(items, kube.get_init_image())
    yield check('initializer', cache.title, cache.ok, f'{len(readiness.COMPUTE)} 台计算节点已缓存', cache.problem, warning=True)


def routes(kube):
    expected = {
        ('lab-portal-candidate', 'lab-portal-candidate'): 8080,
        ('lab-coder-official', 'coder'): 3000,
        ('lab-idp-candidate', 'keycloak'): 8080,
        ('lab-cloud', 'cloud'): 8080,
        ('lab-runtime-system', 'lab-runtime'): 9443,
        ('lab-policy', 'lab-policy-public'): 8099,
        ('lab-policy', 'lab-policy-internal'): 8100,
        ('lab-resources', 'lab-resources'): 18710,
        ('lab-candidate-r8', 'postgres'): 5432,
    }
    slices = kube.get('endpointslices', '-A')['items']
    for item in slices:
        meta = item['metadata']
        key = (meta['namespace'], meta.get('labels', {}).get('kubernetes.io/service-name'))
        if key in expected and expected[key] in {p.get('port') for p in item.get('ports') or []}:
            if any(ep.get('conditions', {}).get('ready') and not ep['conditions'].get('terminating')
                   for ep in item.get('endpoints') or []):
                del expected[key]
    yield check('routes', '内部服务', not expected, '平台和数据库均有就绪端点',
                '检查服务端点 ' + ', '.join(name for _, name in expected))
    index = readiness.index_ready([s for s in slices if s['metadata']['namespace'] == readiness.INDEX])
    yield check('packages', index.title, index.ok, '8443 端点就绪', index.problem)
    yield from observe('platform_database', '平台数据库就绪检查', lambda: database(kube, slices),
                       '检查数据库实例、探针和端点读取权限')


def cluster(*, control_only=False, disk=False, sample=None, student_cache=False):
    try:
        kube = Cluster()
    except Exception:
        yield Result('context', '集群连接', 'fail', '核对 kubectl 和当前上下文，目标集群为 lab-gpu-cloud')
        return
    interval = None
    if control_only and sample is not None:
        # Collect the current status and log summary after the sampling interval.
        from .control_sample import collect
        interval = yield from collect(kube, control.NODE, sample, disk=disk)
    yield from control.health(kube, details=control_only, disk=disk, interval=interval)
    yield from network.health(kube, student_cache=student_cache)
    if control_only:
        return
    yield from filesystems.remote(kube)
    for key, title, inspect in [('capacity', '节点与显卡', capacity), ('services', '平台服务', services),
                                ('routing', '内部服务', routes),
                                ('deployment', '线上版本', releases),
                                ('member_setup', '管理员建号配置', member_setup),
                                ('gpu_telemetry', '显卡采集', telemetry), ('personal', '个人盘文件服务', personal),
                                ('dav_expiry', '个人网盘证书', certificates), ('storage', '个人卷与备份', storage)]:
        yield from observe(key, title, lambda: inspect(kube), '检查集群连通性、读取权限和资源格式')
    yield from observe('workspace_templates', '工作区模板', lambda: workspace_templates(kube),
                       '运行 workspace_templates.py verify，核对 Coder 模板包、部署参数和公共库权限')
    yield from observe('paper_export', '网盘论文批量导出', lambda: export_status(kube),
                       '检查 02 网盘模板、运行实例和论文导出程序')
    yield from observe('student_delivery', '学生权限办理结果', lambda: delivery(kube),
                       '核对 Policy 连接及只读汇总权限，另查学生权限同步')
    yield from observe('gpu_history', '显卡历史记录', lambda: history(kube),
                       '核对 Policy 历史写入、只读汇总权限与数据库 0047')
    yield from observe('home_checks', '个人盘登记与备份', lambda: home_checks(kube),
                       '核对 Policy 连接及只读汇总权限，另查日备覆盖')
