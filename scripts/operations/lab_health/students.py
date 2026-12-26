"""The consumer heartbeat and the outcome for each managed student are independent."""

from . import check, count_groups

NORMAL = {
    'ready': '已办妥',
    'graduated': '已毕业',
    'paused': '已暂停',
    'working': '办理中',
    'waiting': '待首次登录',
}
ATTENTION = {'retry': '自动重试中', 'blocked': '待管理员处理'}
ERRORS = {
    'not_closed': '毕业停用不完整',
    'overdue': '处理超时',
    'disk_failed': '个人盘失败',
    'inconsistent': '权限或回执不符',
}


def delivery(kube):
    counts = kube.student_delivery()
    groups = ERRORS | ATTENTION | NORMAL
    count_groups(counts, groups)
    problem = any(counts[k] for k in ERRORS)
    attention = any(counts[k] for k in ATTENTION)
    summary = '，'.join(f'{label} {counts[k]}' for k, label in groups.items() if counts[k])
    yield check(
        'student_delivery', '学生权限办理结果', not (problem or attention),
        summary or '暂无受管学生', summary + '，请在账号管理中核对', warning=not problem,
    )
