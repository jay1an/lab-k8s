import type { AuditAction } from '../../api/types'
import { trainingStatus } from '../../api/training'

// Group the filter by the operation the administrator is looking for. Every
// public event needs one label, including events recorded by the workers.
export const auditGroups = {
  '账号和权限': {
    'member.create': '创建账号',
    'member.link': '首次登录门户',
    'member.name.request': '申请更新姓名',
    'member.name.updated': '更新姓名',
    'member.name.rejected': '姓名未通过校验',
    'member.password.request': '申请重置密码',
    'member.password.reset': '重置成员密码',
    'user.status.update': '变更账号状态',
    'user.admin.grant': '授予管理权限',
    'user.admin.revoke': '撤销管理权限',
    'user.tier.update': '历史账号调整',
    'gpu_credit.add': '追加本月模拟积分',
    'resource_template.create': '新增资源模板',
    'resource_template.update': '修改资源模板',
    'resource_template.archive': '停用资源模板',
    'user.training.update': '调整独立训练权限',
    'user.budget.update': '变更额度',
    'user.gpu_limit.update': '变更显卡额度',
  },
  '学生服务和毕业': {
    'student.save': '调整学生权限',
    'student.portal': '等待首次登录门户',
    'student.cloud': '等待学生登录网盘',
    'student.teacher': '等待导师登录网盘',
    'student.disk': '准备个人盘',
    'student.ready': '学生服务就绪',
    'student.retry': '重试学生设置',
    'student.blocked': '学生设置需要处理',
    'student.graduate': '申请毕业',
    'student.retiring': '开始停用账号',
    'student.graduated': '毕业停用完成',
  },
  '个人盘和网盘': {
    'home.provision.request': '配置个人盘',
    'home.provision.ready': '个人盘就绪',
    'home.provision.fail': '个人盘配置失败',
    'home.retry': '重试个人盘配置',
    'home.resize.request': '调整个人盘容量',
    'home.resize.ready': '个人盘扩容完成',
    'home.resize.fail': '个人盘扩容失败',
    'home.migration.begin': '开始迁移个人盘',
    'home.migration.switch': '切换个人盘',
    'home.migration.abort': '终止个人盘迁移',
    'student.exchange.enable': '开通实验盘',
    'student.exchange.ready': '实验盘就绪',
    'student.exchange.revoke': '关闭实验盘访问',
    'student.projects.open': '开通网盘项目目录',
    'student.projects.close': '关闭网盘项目访问',
  },
  '申请和审批': {
    'request.create': '提交申请',
    'request.cancel': '撤回申请',
    'request.approve': '批准申请',
    'request.reject': '拒绝申请',
    'grant.issue': '签发授权',
    'grant.revoke': '撤销授权',
    'grant.expire': '授权过期',
  },
  'GPU 任务': {
    'training.submitted': 'GPU 任务 · ' + trainingStatus.submitted,
    'training.preparing': 'GPU 任务 · ' + trainingStatus.preparing,
    'training.queued': 'GPU 任务 · ' + trainingStatus.queued,
    'training.starting': 'GPU 任务 · ' + trainingStatus.starting,
    'training.running': 'GPU 任务 · ' + trainingStatus.running,
    'training.stopping': 'GPU 任务 · ' + trainingStatus.stopping,
    'training.succeeded': 'GPU 任务 · ' + trainingStatus.succeeded,
    'training.failed': 'GPU 任务 · ' + trainingStatus.failed,
    'training.cancelled': 'GPU 任务 · ' + trainingStatus.cancelled,
    'training.timed_out': 'GPU 任务 · ' + trainingStatus.timed_out,
  },
  '工作区和资源': {
    'reservation.create': '预留资源',
    'reservation.commit': '分配资源',
    'reservation.release': '释放资源',
    'reservation.expire': '预留到期',
    'reservation.release.never_created': '释放未启动的工作区预留',
    'binding.register': '登记工作区',
    'binding.conflict': '工作区登记冲突',
    'admission.deny': '拒绝启动',
    'ledger.reconcile': '核对资源',
  },
} as const

export const auditLabels = {
  ...auditGroups['账号和权限'],
  ...auditGroups['学生服务和毕业'],
  ...auditGroups['个人盘和网盘'],
  ...auditGroups['申请和审批'],
  ...auditGroups['GPU 任务'],
  ...auditGroups['工作区和资源'],
} satisfies Record<AuditAction, string>

export function isAuditAction(key: string): key is AuditAction {
  return Object.hasOwn(auditLabels, key)
}
