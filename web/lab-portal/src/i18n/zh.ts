// 统一中文文案。协议字段与枚举保持不变，只翻译展示层。
// 时间统一按实验室时区（新加坡）显示，避免预览机器时区造成误读。
import type { ErrorCode } from '../api/types'
import type {
  ConnectionKind,
  ConnectionStatus,
  ReasonCode,
  ResourceNode,
  SourceName,
  WorkspaceStatus,
} from '../api/resources-types'

import { copy } from './messages'

export { copy }
export const LAB_TIME_ZONE = 'Asia/Singapore'

export function tierLabelZh(tier: string): string {
  switch (tier) {
    case 'basic':
      return '基础成员'
    case 'gpu':
      return 'GPU 成员'
    case 'advanced':
      return '全池成员'
    default:
      return tier
  }
}

export function poolLabelZh(pool: string | undefined): string {
  switch (pool) {
    case 'cpu':
      return 'CPU 池'
    case 'gpu-standard':
      return '标准 GPU 池'
    case 'gpu-premium':
      return '高性能 GPU 池'
    case 'system':
      return '系统池'
    default:
      return pool ?? copy.common.unknown
  }
}

export function requestStatusZh(status: string): string {
  switch (status) {
    case 'PENDING':
      return '待审批'
    case 'APPROVED':
      return '已批准'
    case 'REJECTED':
      return '已拒绝'
    case 'CANCELLED':
      return '已撤回'
    case 'EXPIRED':
      return '已过期'
    default:
      return status
  }
}

export function grantStateZh(state: string): string {
  switch (state) {
    case 'SCHEDULED':
      return '待生效'
    case 'ACTIVE':
      return '生效中'
    case 'EXPIRED':
      return '已过期'
    case 'REVOKED':
      return '已撤销'
    case 'IN_USE':
      return '任务使用中'
    case 'EXHAUSTED':
      return '已用尽'
    default:
      return state
  }
}

export function homeStatusZh(status: string): string {
  switch (status) {
    case 'NOT_CONFIGURED':
      return '未配置'
    case 'PROVISIONING':
      return '配置中'
    case 'READY':
      return '就绪'
    case 'FAILED':
      return '失败'
    case 'SUSPENDED':
      return '已暂停'
    default:
      return status
  }
}

export function workspaceStatusZh(status: WorkspaceStatus): string {
  switch (status) {
    case 'running':
      return copy.workspaces.statusRunning
    case 'starting':
      return copy.workspaces.statusStarting
    case 'stopping':
      return copy.workspaces.statusStopping
    case 'stopped':
      return copy.workspaces.statusStopped
    case 'failed':
      return copy.workspaces.statusFailed
    case 'deleting':
      return copy.workspaces.statusDeleting
    case 'deleted':
      return copy.workspaces.statusDeleted
    default:
      return copy.workspaces.statusUnknown
  }
}

export function agentStatusZh(status: string): string {
  switch (status) {
    case 'connected':
      return copy.workspaces.agentConnected
    case 'connecting':
      return copy.workspaces.agentConnecting
    case 'disconnected':
      return copy.workspaces.agentDisconnected
    default:
      return copy.workspaces.agentUnknown
  }
}

export function roleZh(role: ResourceNode['role']): string {
  switch (role) {
    case 'compute':
      return copy.resources.roleCompute
    case 'control':
      return copy.resources.roleControl
    case 'storage':
      return copy.resources.roleStorage
    default:
      return copy.resources.roleOther
  }
}

export function sourceNameZh(source: SourceName): string {
  switch (source) {
    case 'inventory':
      return copy.resources.sourceInventory
    case 'allocations':
      return copy.resources.sourceAllocations
    case 'metrics':
      return copy.resources.sourceMetrics
    default:
      return copy.resources.sourceGpu
  }
}

export function connectionKindZh(kind: ConnectionKind): string {
  switch (kind) {
    case 'terminal':
      return copy.workspaces.kindTerminal
    case 'jupyterlab':
      return copy.workspaces.kindJupyterlab
    case 'vscode_web':
      return copy.workspaces.kindVscodeWeb
    case 'vscode_desktop':
      return copy.workspaces.kindVscodeDesktop
    case 'ssh':
      return copy.workspaces.kindSsh
    default:
      return copy.workspaces.kindPorts
  }
}

export function connectionStatusZh(status: ConnectionStatus): string {
  switch (status) {
    case 'ready':
      return '可用'
    case 'starting':
      return copy.workspaces.starting
    case 'stopped':
      return copy.workspaces.stoppedState
    case 'not_configured':
      return copy.workspaces.notConfigured
    case 'handoff':
      return copy.workspaces.handoffState
    default:
      return copy.workspaces.unavailable
  }
}

export function reasonZh(code: ReasonCode | null): string | null {
  if (!code) return null
  switch (code) {
    case 'workspace_stopped':
      return '工作区已停止，请先在 Coder 中启动。'
    case 'workspace_starting':
      return '工作区正在启动，请稍候。'
    case 'workspace_stopping':
      return '工作区正在停止。'
    case 'workspace_unavailable':
      return '工作区当前不可用。'
    case 'agent_connecting':
      return 'Agent 正在连接，请稍候。'
    case 'agent_disconnected':
      return 'Agent 未连接，请前往 Coder 检查。'
    case 'agent_selection_required':
      return copy.workspaces.multiAgent
    case 'app_not_configured':
      return '该应用未在此工作区配置。'
    case 'app_starting':
      return '应用正在启动，请稍候。'
    case 'app_unhealthy':
      return '应用健康检查未通过。'
    case 'capability_unknown':
      return '当前无法确认该能力。'
    case 'official_handoff_required':
      return '需要前往 Coder 官方页面完成连接。'
    case 'safe_target_unavailable':
      return '安全目标不可用，已阻止打开。'
    case 'cli_setup_required':
      return '需要先完成 Coder CLI 配置。'
    default:
      return null
  }
}

const errorCodeZh: Partial<Record<ErrorCode, { title: string; body: string }>> = {
  ACCESS_DENIED: { title: copy.errors.permission, body: '请确认登录的是有权限的实验室账号。' },
  UNAUTHENTICATED: { title: copy.errors.session, body: copy.errors.sessionBody },
  NOT_FOUND: { title: copy.errors.notFound, body: copy.errors.notFoundBody },
  VALIDATION_FAILED: { title: '输入有误', body: '请检查填写内容后重试。' },
  CONFLICT: { title: '状态冲突', body: '状态已更新，请刷新后重试。' },
  IDEMPOTENCY_MISMATCH: { title: '重复请求不一致', body: '上次提交的内容与本次不同。请先刷新页面，确认提交结果。' },
  APPROVAL_REQUIRED: { title: '需要审批', body: '该资源池或规格需要管理员批准。' },
  QUOTA_EXCEEDED: { title: '超出额度', body: '所需资源超过当前额度，请调整规格或申请额度。' },
  HOME_NOT_READY: { title: '个人盘尚未就绪', body: '个人存储尚未配置完成，工作区暂时无法启动。' },
  GRANT_EXPIRED: { title: '授权已过期', body: '该授权已到期，请重新申请。' },
  GRANT_REVOKED: { title: '授权已撤销', body: '该授权已被管理员撤销。' },
  STORAGE_UNAVAILABLE: { title: '存储不可用', body: '存储服务暂时不可用，请稍后重试。' },
  NO_CAPACITY: { title: '资源不足', body: '当前没有可用容量，请稍后重试或调整规格。' },
  RATE_LIMITED: { title: copy.errors.rateLimited, body: copy.errors.rateLimitedBody },
  UNAVAILABLE: { title: copy.errors.unavailable, body: copy.errors.unavailableBody },
  INTERNAL: { title: '服务内部错误', body: '操作未完成，请稍后重试。' },
}

export function errorCopy(error: {
  code?: string; status?: number; message?: string; details?: Record<string, unknown>; uncertainWrite?: boolean
} | null): { title: string; body: string; code?: string } {
  if (!error) return { title: copy.errors.generic, body: copy.errors.genericBody }
  if (error.uncertainWrite) {
    return { title: '暂时无法确认操作结果', body: '请先刷新并核对结果，避免重复提交。', code: error.code }
  }
  if (error.code === 'CONFLICT' && error.details?.reason === 'member_pending') {
    return { title: '账号尚未开通', body: '请稍后重试。如果仍然无法进入，请联系管理员继续创建账号。', code: error.code }
  }
  if (error.code === 'CONFLICT' && error.details?.reason === 'member_changed') {
    return { title: '账号信息有变动', body: '请联系管理员核对账号和师生身份，确认后再重试。', code: error.code }
  }
  if (error.code && Object.hasOwn(errorCodeZh, error.code)) {
    const mapped = errorCodeZh[error.code as ErrorCode]!
    return { title: mapped.title, body: mapped.body, code: error.code }
  }
  if (error.status === 0) return { title: copy.errors.unreachable, body: copy.errors.unreachableBody, code: 'NETWORK' }
  if (error.status === 401) return { title: copy.errors.session, body: copy.errors.sessionBody, code: 'UNAUTHENTICATED' }
  if (error.status === 403) return { title: copy.errors.permission, body: copy.errors.permissionBody, code: 'ACCESS_DENIED' }
  if (error.status === 404) return { title: copy.errors.notFound, body: copy.errors.notFoundBody, code: 'NOT_FOUND' }
  if (error.status && error.status >= 500) return { title: copy.errors.unavailable, body: copy.errors.unavailableBody, code: 'UNAVAILABLE' }
  return { title: copy.errors.generic, body: copy.errors.genericBody, code: error.code }
}
