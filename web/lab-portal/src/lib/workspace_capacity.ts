import type { GPUType } from '../api/environments'
import type { GPUAuthorizationView } from '../api/gpu'
import type { Grant, Me } from '../api/types'
import { workspacePermissions, workspaceBaseCards, workspaceGrantCards } from './pool_access'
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

/** Workspace admission uses a single grant. The two API responses may
 * straddle an approval or revocation, so match the grant before counting it. */
function grantCapacity(grants: Grant[], auth: GPUAuthorizationView | null, now: number) {
  const items = new Map(auth?.items?.map((item) => [item.grant_id, item]))
  let extra = 0
  let legacy = 0
  for (const grant of grants) {
    const item = items.get(grant.id)
    if (
      auth?.items &&
      (!item ||
        item.pool !== grant.spec.pool ||
        item.state !== 'ACTIVE' ||
        !(Date.parse(item.valid_from) <= now && now < Date.parse(item.valid_until)))
    )
      continue
    const cards = workspaceGrantCards(grant)
    if (grant.spec.gpu_scope === 'tier_extra') extra = Math.max(extra, cards)
    const free = item?.remaining_cards ?? cards
    if (Number.isSafeInteger(free)) legacy = Math.max(legacy, Math.min(free, cards))
  }
  return { extra, legacy }
}

/** Account allowance, independent of free hardware and images. */
export function gpuAllowance(
  me: Me | null,
  pool: WorkspacePool,
  auth: GPUAuthorizationView | null,
  workspaceId?: string,
) {
  const now = Date.now()
  const { access, active, blocksApplication } = workspacePermissions(me, pool, workspaceId, now)
  const poolView = auth?.pools?.[pool]
  const allowed = access.allowed && pool !== 'cpu'
  const result = (remainingCards: number) => ({ access, allowed, remainingCards, poolView, blocksApplication })
  if (!allowed || !me) return result(0)

  const grants = grantCapacity(active, auth, now)
  if (poolView) {
    if (poolView.pool !== pool) return result(0)
    const limit = poolView.effective_limit_cards ?? poolView.account_limit_cards
    const base = poolView.base_cards ?? poolView.account_limit_cards
    const extra = poolView.extra_cards ?? 0
    const counts = [
      limit,
      base,
      extra,
      poolView.account_used_cards,
      poolView.account_reserved_cards,
      poolView.remaining_cards,
    ]
    if (!counts.every((n) => Number.isSafeInteger(n) && n >= 0)) return result(0)
    const confirmedBase = poolView.base_cards == null ? base : Math.min(base, workspaceBaseCards(me, pool))
    const usable = Math.min(limit, confirmedBase + Math.min(grants.extra, extra))
    const unreserved = usable - poolView.account_used_cards - poolView.account_reserved_cards
    return result(Math.max(0, Math.min(poolView.remaining_cards, unreserved)))
  }

  // Older APIs report active grants and account-wide totals separately.
  const account = auth?.account_remaining_cards ?? grants.legacy
  if (!Number.isSafeInteger(account) || account < 0) return result(0)
  return result(access.kind === 'grant' ? Math.min(account, grants.legacy) : account)
}

// An application adds cards to the base limit. Never suggest another
// grant while the old one is live, scheduled or still being released.
function canRequestExtra(
  me: Me | null,
  pool: WorkspacePool,
  { poolView, remainingCards, blocksApplication }: ReturnType<typeof gpuAllowance>,
) {
  if (!me || me.subject.status !== 'active' || pool === 'cpu' || poolView?.pool !== pool) return false
  if (!me.pools.some((p) => p.id === pool && p.open) || me.usage.limits.max_workspaces === 0) return false

  // The two responses can straddle an approval or a revocation. Keep the
  // conservative launch limit until both report the same unused base.
  const base = workspaceBaseCards(me, pool)
  if (!Number.isSafeInteger(base) || base < 0 || base !== remainingCards) return false
  if (poolView.base_cards !== base || poolView.effective_limit_cards !== base || poolView.extra_cards !== 0)
    return false
  if (poolView.account_used_cards !== 0 || poolView.account_reserved_cards !== 0) return false

  return !blocksApplication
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
