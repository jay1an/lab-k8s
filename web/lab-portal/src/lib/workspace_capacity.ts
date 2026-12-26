import type { GPUType } from '../api/environments'
import { activeGrantCount, type GPUAuthorizationView } from '../api/gpu'
import type { Me } from '../api/types'
import { poolAccess, workspaceBaseCards } from './pool_access'
import type { WorkspacePool } from './workspace_catalog'

/** One workspace cannot combine cards from different nodes. Older catalogues
 * omit the per-node limit and can only be trusted for one card. */
export function singleNodeCards(type: GPUType | undefined): number | null {
  if (!type || !type.capacity_known || type.available == null) return null
  if (type.max_single_node === null) return null
  const perNode = type.max_single_node ?? 1
  if (!Number.isInteger(perNode) || !Number.isInteger(type.available)) return null
  if (!type.schedulable || !type.whole_card || type.mixed_card_node) return 0
  return Math.max(0, Math.min(type.available, perNode))
}

/** This is the account's allowance, independent of free hardware and images. */
export function gpuAllowance(me: Me | null, pool: WorkspacePool, auth: GPUAuthorizationView | null) {
  const access = poolAccess(me, pool)
  const poolView = auth?.pools?.[pool]
  const active = me?.subject.status === 'active' && me.pools.some(p => p.id === pool && p.open)
  const allowed = active && (access.allowed || (poolView?.base_cards ?? 0) > 0)
  if (!allowed || pool === 'cpu') return { access, allowed: false, remainingCards: 0, poolView }

  if (poolView) {
    const limit = poolView.effective_limit_cards ?? poolView.account_limit_cards
    const counts = [limit, poolView.account_used_cards, poolView.account_reserved_cards, poolView.remaining_cards]
    const unreserved = limit - poolView.account_used_cards - poolView.account_reserved_cards
    const remainingCards = counts.every(n => Number.isSafeInteger(n) && n >= 0)
      ? Math.max(0, Math.min(poolView.remaining_cards, unreserved)) : 0
    return { access, allowed, remainingCards, poolView }
  }

  // Older APIs report active grants and account-wide totals separately.
  const now = Date.now()
  const item = auth?.items.find(row => row.pool === pool && row.state === 'ACTIVE' &&
    Date.parse(row.valid_from) <= now && Date.parse(row.valid_until) > now)
  const granted = activeGrantCount(me, pool)
  const account = auth ? auth.account_remaining_cards : granted
  const cap = item?.remaining_cards ?? (access.kind === 'grant' ? granted : account)
  const remainingCards = Math.max(0, Math.min(account, cap))
  return { access, allowed, remainingCards, poolView }
}

// An application adds cards to the base limit. Never suggest another
// grant while the old one is live, scheduled or still being released.
function canRequestExtra(
  me: Me | null,
  pool: WorkspacePool,
  { poolView, remainingCards }: ReturnType<typeof gpuAllowance>,
) {
  if (!me || me.subject.status !== 'active' || pool === 'cpu' || poolView?.pool !== pool) return false
  if (!me.pools.some(p => p.id === pool && p.open) || me.usage.limits.max_workspaces === 0) return false

  // The two responses can straddle an approval or a revocation. Keep the
  // conservative launch limit until both report the same unused base.
  const base = workspaceBaseCards(me, pool)
  if (!Number.isSafeInteger(base) || base < 0 || base !== remainingCards) return false
  if (poolView.base_cards !== base || poolView.effective_limit_cards !== base || poolView.extra_cards !== 0)
    return false
  if (poolView.account_used_cards !== 0 || poolView.account_reserved_cards !== 0) return false

  return !me.grants.some(g => g.spec.pool === pool && g.spec.gpu_scope !== 'training' &&
    (g.state === 'SCHEDULED' || g.state === 'ACTIVE'))
}

/** Only the selector can go beyond the launch limit. Server-side admission
 * and the final Coder preflight always use the actual allowance. */
export function workspaceCardLimits(
  me: Me | null,
  pool: WorkspacePool,
  auth: GPUAuthorizationView | null,
  hardware: number,
  portal: boolean,
) {
  const quota = gpuAllowance(me, pool, auth)
  const launchLimit = Math.min(hardware, quota.remainingCards)
  const selectionLimit = portal && canRequestExtra(me, pool, quota) ? hardware : launchLimit
  return { ...quota, launchLimit, selectionLimit }
}
