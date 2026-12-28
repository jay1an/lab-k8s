import { hasReadyHome } from './homeDisk'
import { grantWindow } from './grantWindow'
import type { Grant, Me, PoolId } from '../api/types'

export function workspaceBaseCards(me: Me, pool: PoolId): number {
  if (pool === 'gpu-standard') return me.usage.limits.gpu_standard ?? 0
  if (pool === 'gpu-premium') return me.usage.limits.gpu_premium ?? 0
  return 0
}

type PoolAccess = {
  allowed: boolean
  kind: 'direct' | 'grant' | 'planned' | 'bound' | 'expired' | 'none'
}

export function workspaceGrantCards(grant: Grant) {
  const { pool, max_spec: spec } = grant.spec
  const cards = pool === 'gpu-standard' ? spec?.gpu_standard : spec?.gpu_premium
  return Number.isSafeInteger(cards) && cards > 0 ? cards : 0
}

/** A grant tied to one workspace can restart it, but never admits a new one.
 * Treat pending applications separately: a partial response must not offer
 * more cards or encourage a duplicate application. */
export function workspacePermissions(me: Me | null, poolId: PoolId, workspaceId?: string, now = Date.now()) {
  const active: Grant[] = []
  let blocksApplication = false
  const result = (kind: PoolAccess['kind']) => ({
    access: { kind, allowed: kind === 'direct' || kind === 'grant' },
    active,
    blocksApplication,
  })
  if (me?.subject.status !== 'active') return result('none')
  const pool = me.pools.find((p) => p.id === poolId)
  if (!pool?.open) return result('none')

  let bound = false
  let planned = false
  let expired = false
  for (const g of me.grants) {
    if (g.spec.pool !== poolId || g.spec.gpu_scope === 'training') continue
    const phase = grantWindow(g, me.subject.coder_user_id, now)
    if (phase === 'none') continue
    if (phase !== 'expired') blocksApplication = true
    if (poolId !== 'cpu' && workspaceGrantCards(g) === 0) continue
    if (g.workspace_id != null && g.workspace_id !== workspaceId) {
      if (phase === 'active' || phase === 'planned') bound = true
      continue
    }
    if (phase === 'expired') expired = true
    if (phase === 'planned') planned = true
    if (phase === 'active') active.push(g)
  }

  if (workspaceBaseCards(me, poolId) > 0) return result('direct')
  if (active.length) return result('grant')
  if (!pool.requires_approval_for.includes(me.subject.tier)) return result('direct')
  if (planned) return result('planned')
  if (bound) return result('bound')
  return result(expired ? 'expired' : 'none')
}

export function poolAccess(me: Me | null, poolId: PoolId): PoolAccess {
  return workspacePermissions(me, poolId).access
}

/** Keep the welcome page and its navigation in sync. Existing disks under
 * maintenance must keep their usual shortcuts, grants and history. */
export function awaitingFirstHome(me: Me | null): boolean {
  return (
    !!me &&
    me.subject.status === 'active' &&
    me.subject.tier === 'basic' &&
    !me.subject.is_admin &&
    me.home.quota.hard_limit_bytes == null &&
    ['NOT_CONFIGURED', 'PROVISIONING', 'FAILED'].includes(me.home.status)
  )
}

type CPUAccess = { open: boolean; requires_approval_for: string[] } | undefined
type CPUIssue = { message: string; action?: 'apply' | 'storage' }

/** 入口按原因提供下一步操作，避免依赖中文提示的具体措辞。 */
export function cpuCreationIssue(me: Me | null, pool: CPUAccess): CPUIssue | null {
  if (!me) return { message: '账号信息尚未加载，请刷新后重试。' }
  if (me.subject.status !== 'active') return { message: '账号已停用，请联系管理员恢复。' }
  if (!pool) return { message: '暂时无法读取 CPU 资源，请刷新后重试。' }
  if (!pool.open) return { message: 'CPU 资源池当前未开放。' }
  if (pool.requires_approval_for.includes(me.subject.tier))
    return { action: 'apply', message: '创建 CPU 工作区仍需审批。' }
  if (me.home.status === 'PROVISIONING')
    return { action: 'storage', message: '个人盘正在配置，完成后即可创建工作区。' }
  if (me.home.status === 'FAILED') return { action: 'storage', message: '个人盘配置失败，请联系管理员。' }
  if (!hasReadyHome(me.home))
    return { action: 'storage', message: '个人盘尚未就绪，请检查容量和状态。' }
  return null
}

export function cpuCreationBlocker(me: Me | null, pool: CPUAccess): string | null {
  return cpuCreationIssue(me, pool)?.message ?? null
}
