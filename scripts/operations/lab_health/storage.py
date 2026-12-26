"""Correlate current claims with volume health and the two existing backup groups."""
from collections import Counter
from datetime import datetime, timezone
import json

from r71 import readiness
from . import age_seconds, check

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


def volume_checks(claims, volumes, backups, now=None):
    # Detached volumes often have unknown robustness. Their last backup
    # and binding still matter. Ignore unrelated PVCs (e.g. the pip cache).
    eligible = [row for row in claims if row[0].startswith('coder-u-') and row[2] in GROUPS]
    index = {}
    for volume in volumes:
        binding = volume['status'].get('kubernetesStatus') or {}
        key = (binding.get('namespace'), binding.get('pvcName'), binding.get('pvName'))
        index.setdefault(key, []).append(volume)
    counts = Counter()
    recent = recent_daily(backups, now)
    for namespace, name, driver, pv, phase in eligible:
        current = index.get((namespace, name, pv), [])
        if not pv or phase != 'Bound' or len(current) != 1:
            counts['binding'] += 1
            continue
        item, = current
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

    total = len(eligible)
    summary = f"{counts['attached']} 块已挂载，{counts['detached']} 块已卸载"
    yield check('volumes', '学生数据卷', total > 0 and not (counts['binding'] + counts['unhealthy']),
                summary, f"核对绑定和健康状态，共 {total} 块，绑定异常 {counts['binding']}，状态异常 {counts['unhealthy']}")
    if counts['transition']:
        yield check('moving', '卷状态变化', False, '', f"{counts['transition']} 块正在切换，请稍后复核", warning=True)
    yield check('backup_coverage', '日备覆盖', total > 0 and counts['fresh'] + counts['new'] == total,
                f"{counts['fresh']}/{total} 块有近期备份，{counts['new']} 块新卷待首备",
                f"绑定异常 {counts['binding']} 块，配置异常 {counts['uncovered']} 块，超时 {counts['late']} 块")


def receipt_check(kube):
    """A successful NAS copy does not prove the portal received its status."""
    counts = kube.home_receipts()
    groups = ('current', 'initial', 'pending', 'missing', 'stale', 'failed', 'late')
    if (any(type(counts[k]) is not int or counts[k] < 0 for k in (*groups, 'total'))
            or sum(counts[k] for k in groups) != counts['total']):
        raise ValueError('inconsistent home receipt counts')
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
    target = kube.get('backuptargets.longhorn.io', 'nas-main', '-n', LONGHORN)['status']
    detached = kube.get('settings.longhorn.io', 'allow-recurring-job-while-volume-detached', '-n', LONGHORN)
    yield check('backup_target', 'Longhorn 备份目标',
                target.get('available') is True and age_seconds(target.get('lastSyncedAt')) <= 3600
                and detached.get('value') == 'true',
                'NAS 可用，停机卷也能日备', '检查 NAS、目标同步和停机卷日备设置')
    jobs = kube.get('cronjobs', '-n', LONGHORN)['items']
    recurring = kube.get('recurringjobs.longhorn.io', '-n', LONGHORN)['items']
    yield schedules(recurring, jobs)
