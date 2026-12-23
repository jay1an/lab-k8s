"""Correlate current claims with volume health and the two existing backup groups."""
from collections import Counter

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
        if (rule.get('task') != 'backup-force-create' or rule.get('groups') != [group] or rule.get('retain') != 7
                or job.get('spec', {}).get('suspend')
                or age_seconds(job.get('status', {}).get('lastSuccessfulTime'), now) > MAX_AGE):
            issues.append(name)
    return check('storage_tasks', 'Longhorn 日备', not issues, '两组均已运行，分别保留 7 点',
                 '核对执行时间、分组和保留设置 ' + ', '.join(issues))


def volume_checks(claims, volumes, now=None):
    # Detached volumes often have unknown robustness. Their last backup
    # and binding still matter. Ignore unrelated PVCs (e.g. the pip cache).
    eligible = [row for row in claims if row[0].startswith('coder-u-') and row[2] in GROUPS]
    index = {}
    for volume in volumes:
        binding = volume['status'].get('kubernetesStatus') or {}
        key = (binding.get('namespace'), binding.get('pvcName'), binding.get('pvName'))
        index.setdefault(key, []).append(volume)
    counts = Counter()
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
        if meta.get('labels', {}).get(key) != 'enabled':
            counts['uncovered'] += 1
        elif age_seconds(status.get('lastBackupAt'), now) <= MAX_AGE:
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
                f"绑定异常 {counts['binding']} 块，未入组 {counts['uncovered']} 块，超时 {counts['late']} 块")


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
    yield from volume_checks(claims, volumes)
    jobs = kube.get('cronjobs', '-n', LONGHORN)['items']
    recurring = kube.get('recurringjobs.longhorn.io', '-n', LONGHORN)['items']
    yield schedules(recurring, jobs)
