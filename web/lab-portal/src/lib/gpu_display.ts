import type { AccessRequest, Grant, ResourceSpec } from '../api/types'

export interface TierView {
  tier: 'standard' | 'premium'
  count: number
  extra: boolean
  training: boolean
}

// Older records can omit the scope. Infer a tier only from a positive card
// count in the matching pool, with no model selected. Never invent a card.
function tierView(
  pool: AccessRequest['pool'],
  scope: AccessRequest['gpu_scope'],
  spec: ResourceSpec | undefined,
): TierView | null {
  if (!spec || (pool !== 'gpu-standard' && pool !== 'gpu-premium') || spec.gpu_type_id) return null
  if (scope != null && scope !== 'tier' && scope !== 'tier_extra' && scope !== 'training') return null
  const standard = pool === 'gpu-standard'
  const count = standard ? spec.gpu_standard : spec.gpu_premium
  const other = standard ? spec.gpu_premium : spec.gpu_standard
  if (!Number.isSafeInteger(count) || count <= 0 || (other ?? 0) !== 0) return null
  return {
    tier: standard ? 'standard' : 'premium',
    count,
    extra: scope === 'tier_extra',
    training: scope === 'training',
  }
}

export function requestTierView(request: AccessRequest): TierView | null {
  return tierView(request.pool, request.gpu_scope, request.spec)
}

export function grantTierView(grant: Grant): TierView | null {
  return tierView(grant.spec?.pool, grant.spec?.gpu_scope, grant.spec?.max_spec)
}

export function tierLabel(view: TierView): string {
  const name = view.tier === 'premium' ? '高级' : '标准'
  if (view.training) return '单次训练 · ' + view.count + ' 张' + name + ' GPU'
  return name + ' GPU · ' + (view.extra ? '额外 ' : '') + view.count + ' 张'
}
