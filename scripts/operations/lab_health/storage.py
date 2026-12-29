"""Correlate current claims with volume health and the two existing backup groups."""
from collections import Counter
from datetime import datetime, timezone
import json

from r71 import readiness
from . import age_seconds, check, count_groups, observe

LONGHORN = 'longhorn-system'
GROUPS = {'lab-home-longhorn': 'coder-home', 'lab-exchange-longhorn': 'lab-exchange'}
DAILY = {group + '-daily': group for group in GROUPS.values()}
MAX_AGE = 27 * 3600


def schedules(recurring, jobs, now=None):
    configured = {r['metadata']['name']: r['spec'] for r in recurring}
    actual = {job['metadata']['name']: job for job in jobs}
    issues = []
    for name, group in DAILY.items():
        rule, job = configured.get(name, {}), actual.get(name, {})
        expected = '5 18 * * *' if group == 'coder-home' else '35 18 * * *'
        if (rule.get('task') != 'backup-force-create' or rule.get('groups') != [group] or rule.get('retain') != 7
                or rule.get('labels', {}).get('lab.example/purpose') != name
                or rule.get('cron') != expected or job.get('spec', {}).get('schedule') != expected
                or job.get('spec', {}).get('suspend') or job.get('spec', {}).get('timeZone')
                or age_seconds(job.get('status', {}).get('lastSuccessfulTime'), now) > MAX_AGE):
            issues.append(name)
    return check('storage_tasks', 'Longhorn 日备', not issues, '两组均已运行，分别保留 7 点',
                 '核对执行时间、分组和保留设置 ' + ', '.join(issues))


def byte_count(value):
    """Longhorn serializes a positive int64 capacity as a decimal string."""
    if isinstance(value, str) and 0 < len(value) <= 19 and value.isascii() and value.isdecimal():
        if not value.startswith('0') and int(value) < 2**63:
            return int(value)
    return None


def recent_daily(backups, now):
    """Match both recorded bindings. A recent manual copy cannot mask a missed daily backup."""
    now = now or datetime.now(timezone.utc)
    recent = set()
    for backup in backups:
        meta = backup.get('metadata', {})
        spec, status = backup.get('spec', {}), backup.get('status', {})
        labels, original = status.get('labels') or {}, spec.get('labels') or {}
        job = labels.get('RecurringJob')
        size = byte_count(status.get('volumeSize'))
        created = age_seconds(status.get('snapshotCreatedAt'), now)
        finished = age_seconds(status.get('backupCreatedAt'), now)
        if (not meta.get('uid') or not meta.get('name') or status.get('error') or size is None
                or not 0 <= finished <= created <= MAX_AGE or not status.get('volumeName')
                or job not in DAILY or meta.get('deletionTimestamp') or status.get('backupTargetName') != 'nas-main'
                or status.get('state') != 'Completed' or status.get('progress') != 100
                or not spec.get('snapshotName') or status.get('snapshotName') != spec['snapshotName']
                or any(row.get('RecurringJob') != job or row.get('lab.example/purpose') != job
                       for row in (labels, original))):
            continue
        try:
            current, saved = [json.loads(row.get('KubernetesStatus', '')) for row in (labels, original)]
            binding = tuple(current[k] for k in ('namespace', 'pvcName', 'pvName'))
            if all(isinstance(s, str) and s for s in binding) and binding == (
                    saved['namespace'], saved['pvcName'], saved['pvName']):
                recent.add((DAILY[job], status['volumeName'], size, *binding))
        except (ValueError, KeyError, TypeError):
            continue
    return recent


def current_volumes(claims, volumes):
    # Detached volumes often have unknown robustness. Their last backup
    # and binding still matter. Ignore unrelated PVCs (e.g. the pip cache).
    eligible = [row for row in claims if row[0].startswith('coder-u-') and row[2] in GROUPS]
    index = {}
    for volume in volumes:
        binding = volume['status'].get('kubernetesStatus') or {}
        key = (binding.get('namespace'), binding.get('pvcName'), binding.get('pvName'))
        index.setdefault(key, []).append(volume)
    for namespace, name, driver, pv, phase in eligible:
        current = index.get((namespace, name, pv), [])
        item = current[0] if pv and phase == 'Bound' and len(current) == 1 else None
        yield namespace, name, driver, pv, item


# A missing annotation and a confirmed empty condition are different.
# Project only that distinction. Raw scheduler messages can include paths,
# node names and volume identifiers and must not enter the health report.
SCHEDULING = (
    'go-template={{range .items}}{{.metadata.name}}{{"\\t"}}{{.spec.storageClassName}}{{"\\t"}}'
    '{{range $key, $value := .metadata.annotations}}{{if eq $key "longhorn.io/volume-scheduling-error"}}'
    '{{if eq $value ""}}clear{{else}}reported{{end}}{{end}}{{end}}{{"\\n"}}{{end}}'
)


def scheduling(kube, claims, volumes):
    reports = {}
    for row in kube.get('pv', output=SCHEDULING).splitlines():
        pv, storage_class, marker = row.split('\t')
        if pv in reports or marker not in ('', 'clear', 'reported'):
            raise ValueError('ambiguous scheduling observation')
        reports[pv] = (storage_class, marker)

    counts = Counter()
    for _, _, driver, pv, item in current_volumes(claims, volumes):
        conditions = [c for c in (item or {}).get('status', {}).get('conditions', [])
                      if c.get('type') == 'Scheduled']
        report = reports.get(pv)
        if len(conditions) != 1 or not report or report[0] != driver:
            counts['unknown'] += 1
        elif conditions[0].get('status') == 'False' or report[1] == 'reported':
            counts['blocked'] += 1
        elif conditions[0].get('status') != 'True' or report[1] != 'clear':
            counts['unknown'] += 1
        else:
            counts['ok'] += 1
    total = sum(counts.values())
    yield check('scheduling', '学生卷调度回报', total > 0 and counts['ok'] == total,
                f'{total} 块的调度条件和卷记录一致',
                f"调度提示 {counts['blocked']} 块，未确认 {counts['unknown']} 块，共 {total} 块，"
                "核对 Longhorn 和控制面卷更新", warning=True)


def volume_checks(claims, volumes, backups, now=None):
    counts = Counter()
    recent = recent_daily(backups, now)
    total = 0
    for namespace, name, driver, pv, item in current_volumes(claims, volumes):
        total += 1
        if item is None:
            counts['binding'] += 1
            continue
        status, meta = item['status'], item['metadata']
        state, health = status.get('state'), status.get('robustness')
        if (meta.get('deletionTimestamp') or health == 'faulted' or
                (state == 'attached' and health != 'healthy') or
                (state == 'detached' and health not in ('healthy', 'unknown'))):
            counts['unhealthy'] += 1
        elif state in ('attached', 'detached'):
            counts[state] += 1
        else:
            counts['transition'] += 1
        key = 'recurring-job-group.longhorn.io/' + GROUPS[driver]
        size = byte_count(item['spec'].get('size'))
        if (meta.get('labels', {}).get(key) != 'enabled' or size is None
                or item['spec'].get('backupTargetName') != 'nas-main'):
            counts['uncovered'] += 1
        elif (GROUPS[driver], meta.get('name'), size, namespace, name, pv) in recent:
            counts['fresh'] += 1
        elif not status.get('lastBackupAt') and age_seconds(meta.get('creationTimestamp'), now) < MAX_AGE:
            counts['new'] += 1
        else:
            counts['late'] += 1

    summary = f"{counts['attached']} 块已挂载，{counts['detached']} 块已卸载"
    yield check('volumes', '学生数据卷', total > 0 and not (counts['binding'] + counts['unhealthy']),
                summary, f"核对绑定和健康状态，共 {total} 块，绑定异常 {counts['binding']}，状态异常 {counts['unhealthy']}")
    if counts['transition']:
        yield check('moving', '卷状态变化', False, '', f"{counts['transition']} 块正在切换，请稍后复核", warning=True)
    yield check('backup_coverage', '日备覆盖', total > 0 and counts['fresh'] + counts['new'] == total,
                f"{counts['fresh']}/{total} 块有近期备份，{counts['new']} 块新卷待首备",
                f"绑定异常 {counts['binding']} 块，配置异常 {counts['uncovered']} 块，超时 {counts['late']} 块")


def home_checks(kube):
    """One transaction for three independent facts. A healthy backup cannot confirm replica placement."""
    snapshot = kube.home_receipts()
    if not isinstance(snapshot, dict) or snapshot.keys() != {'receipts', 'locations', 'bindings'}:
        raise ValueError('incomplete home health snapshot')
    yield from observe('home_bindings', '账号与磁盘归属', lambda: binding_check(snapshot['bindings']),
                       '核对存储身份与个人盘开通记录')
    yield from observe('home_receipts', '个人盘备份回执', lambda: receipt_check(snapshot['receipts']),
                       '核对个人盘备份回执汇总')
    yield from observe('home_locations', '个人盘副本位置', lambda: location_check(snapshot['locations']),
                       '核对个人盘位置记录')


def location_check(counts):
    count_groups(counts, ('current', 'initial', 'stale', 'missing', 'invalid'))
    summary = f"{counts['current']}/{counts['total']} 块位置有效，{counts['initial']} 块等待首次上报"
    yield check('home_locations', '个人盘副本位置',
                counts['current'] + counts['initial'] == counts['total'], summary,
                f"{summary}，缺失 {counts['missing']}，已过期 {counts['stale']}，无效 {counts['invalid']}。"
                '检查 Runtime 副本读取权限及位置上报', warning=not counts['invalid'])


def binding_check(counts):
    reasons = {
        'shared': '账号间共用编号',
        'invalid': '编号无效',
        'reused': '重复占卷',
        'changed': '同一账号编号不一致',
        'unconfirmed': '开通凭证不符',
    }
    count_groups(counts, ('ok', *reasons))
    summary = f"{counts['ok']}/{counts['total']} 个账号登记一致"
    problems = '，'.join(f'{label} {counts[k]}' for k, label in reasons.items() if counts[k])
    yield check('home_bindings', '账号与磁盘归属', not problems, summary, f'{summary}，{problems}')


def receipt_check(counts):
    """A successful NAS copy does not prove the portal received its status."""
    groups = ('current', 'initial', 'pending', 'missing', 'stale', 'failed', 'late')
    count_groups(counts, groups)
    total, current, initial = counts['total'], counts['current'], counts['initial']
    errors = counts['missing'] + counts['stale'] + counts['late'] + counts['failed']
    summary = f'{current}/{total} 块回执正常，{initial} 块等首次确认'
    yield check('home_receipts', '个人盘备份回执', current + initial == total, summary,
                f"{summary}，缺失 {counts['missing']}，更新超时 {counts['stale']}，"
                f"备份失败 {counts['failed']}，日备过期 {counts['late']}，状态待确认 {counts['pending']}",
                warning=not errors)


def storage(kube):
    for key, item in (
        ('class', readiness.home_class(kube.get('sc', readiness.HOME_CLASS))),
        ('space', readiness.home_disks(kube.get('nodes.longhorn.io', '-n', LONGHORN)['items'])),
    ):
        yield check(key, item.title, item.ok, '通过', item.problem)
    claims = kube.rows('persistentvolumeclaims',
                       ['.metadata.namespace', '.metadata.name', '.spec.storageClassName',
                        '.spec.volumeName', '.status.phase'])
    volumes = kube.get('volumes.longhorn.io', '-n', LONGHORN)['items']
    backups = kube.get('backups.longhorn.io', '-n', LONGHORN)['items']
    yield from volume_checks(claims, volumes, backups)
    yield from observe('scheduling', '学生卷调度回报', lambda: scheduling(kube, claims, volumes),
                       '核对卷元数据读取和调度条件')
    target = kube.get('backuptargets.longhorn.io', 'nas-main', '-n', LONGHORN)['status']
    detached = kube.get('settings.longhorn.io', 'allow-recurring-job-while-volume-detached', '-n', LONGHORN)
    yield check('backup_target', 'Longhorn 备份目标',
                target.get('available') is True and age_seconds(target.get('lastSyncedAt')) <= 3600
                and detached.get('value') == 'true',
                'NAS 可用，停机卷也能日备', '检查 NAS、目标同步和停机卷日备设置')
    jobs = kube.get('cronjobs', '-n', LONGHORN)['items']
    recurring = kube.get('recurringjobs.longhorn.io', '-n', LONGHORN)['items']
    yield schedules(recurring, jobs)
