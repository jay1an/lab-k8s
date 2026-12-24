import { grantGPUType } from '../api/gpu'
import type { Grant, Me } from '../api/types'
import type { TrainingTier } from '../api/training'
import type { TrainingDraft } from './trainingInput'

export const trainingPool = 'gpu-standard'
export const poolFor = (tier: TrainingTier = 'standard') => tier === 'premium' ? 'gpu-premium' : trainingPool
const fieldFor = (tier: TrainingTier = 'standard') => tier === 'premium' ? 'gpu_premium' : 'gpu_standard'

// Only the requested tier, total cards and suggested duration cross tabs.
// The approval form recomputes the shortfall against a fresh account view.
export function trainingRequest(minutes = 60, cards = 1, tier: TrainingTier = 'standard') {
  const hours = Number.isInteger(minutes) && minutes >= 1 && minutes <= 1440 ? Math.ceil(minutes / 60) + 1 : 2
  return '/requests/new?pool=' + poolFor(tier) + '&for=training&hours=' + hours + (cards > 1 ? '&cards=' + cards : '')
}

export function extraTaskCards(me: Me, cards: number, tier: TrainingTier = 'standard') {
  const base = me.usage.limits[fieldFor(tier)] ?? 0
  return Math.max(0, cards - base)
}

export function hasTaskAccess(me: Me, cards: number, tier: TrainingTier = 'standard', now = Date.now()) {
  const extra = extraTaskCards(me, cards, tier)
  return extra === 0 || me.grants.some(g => g.spec.gpu_scope === 'tier_extra' &&
    trainingGrant(g, me.subject.coder_user_id, 1000, 2 ** 31, now, tier) && g.spec.max_spec[fieldFor(tier)] >= extra)
}

// Existing grant links open the default, single-card training form.
export function canUseTrainingGrant(me: Me, grant: Grant, now = Date.now()) {
  if (grant.remaining_cards != null && !(grant.remaining_cards > 0)) return false
  if (grant.spec.gpu_scope === 'tier' && (me.usage.limits.gpu_standard ?? 0) < 1) return false
  return ['cpu', trainingPool].every(id => me.pools.some(p => p.id === id && p.open)) &&
    trainingGrant(grant, me.subject.coder_user_id, 1000, 2 ** 31, now)
}

function trainingGrant(g: Grant, owner: string, cpu: number, bytes: number, now: number,
                       tier: TrainingTier = 'standard', type?: string) {
  if (g.subject_id !== owner || g.state !== 'ACTIVE' || g.spec.pool !== poolFor(tier) ||
      g.workspace_id || g.revoked_at || !(Date.parse(g.valid_from) <= now && Date.parse(g.valid_until) > now) ||
      !(g.spec.max_concurrent > 0 && g.uses_consumed < g.spec.max_uses)) return false
  const max = g.spec.max_spec
  if (max[fieldFor(tier)] < 1 || (tier === 'premium' ? max.gpu_standard : max.gpu_premium) > 0) return false
  if (g.spec.gpu_scope === 'tier_extra' || g.spec.gpu_scope === 'tier') return true
  return grantGPUType(g) === (type ?? 'tesla-t4-16gb') && max.cpu_millicores >= cpu && max.memory_bytes >= bytes
}

// Queue estimate only. Policy checks the authoritative ledger at admission
// and dispatch. Separate grants cannot be stacked for a single task.
export function trainingCapacity(me: Me, draft: TrainingDraft, now = Date.now()) {
  const { limits, effective, usage, reserved } = me.usage
  const cpu = draft.cpu * 1000
  const bytes = draft.memory_gib * 2 ** 30
  const key = fieldFor(draft.gpu_tier)
  const count = draft.gpu_count ?? 1
  const baseCards = limits[key] ?? 0
  const used = (usage[key] ?? 0) + (reserved[key] ?? 0)
  const baseAvailable = baseCards - used >= count && (effective[key] ?? 0) >= count
  const grants = me.grants.filter(g => trainingGrant(g, me.subject.coder_user_id, cpu, bytes, now,
    draft.gpu_tier, draft.gpu_type_id))
  const extra = grants.find(g => g.spec.gpu_scope === 'tier_extra' && baseCards + g.spec.max_spec[key] >= count)
  const legacy = grants.find(g => !['tier', 'tier_extra'].includes(g.spec.gpu_scope || '') && g.spec.max_spec[key] >= count)
  const cpuLimit = limits.cpu_millicores ?? 0
  const memoryLimit = limits.memory_bytes ?? 0
  const needsLegacy = cpu > cpuLimit || bytes > memoryLimit
  const addition = needsLegacy ? legacy : extra ?? legacy
  const needsGrant = baseCards < count && !extra && !legacy
  const lowQuota = cpuLimit < 500 || memoryLimit < 512 * 2 ** 20 || (!legacy && needsLegacy)
  const waiting: string[] = []
  if ((effective.cpu_millicores ?? 0) < (legacy ? 500 : cpu)) waiting.push('CPU')
  if ((effective.memory_bytes ?? 0) < (legacy ? 512 * 2 ** 20 : bytes)) waiting.push('内存')
  if (!baseAvailable && used + count > baseCards + (addition?.spec.max_spec[key] ?? 0)) waiting.push('GPU')
  const dependsOn = !baseAvailable ? addition : needsLegacy ? legacy : undefined
  return { needsGrant, lowQuota, waiting, expires: dependsOn?.valid_until }
}
