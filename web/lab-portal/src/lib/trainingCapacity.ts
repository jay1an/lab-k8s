import { grantGPUType } from '../api/gpu'
import type { Grant, Me } from '../api/types'
import type { TrainingDraft } from './trainingInput'

export const trainingPool = 'gpu-standard'

// Only carry the suggested authorization period to the other tab. User
// input (script, arguments and project locations) stays on the task form.
export function trainingRequest(minutes = 60) {
  const hours = Number.isInteger(minutes) && minutes >= 1 && minutes <= 1440 ? Math.ceil(minutes / 60) + 1 : 2
  return '/requests/new?pool=' + trainingPool + '&for=training&hours=' + hours
}

// One unbound extra-card allowance already covers the standard task.
// A legacy grant with its own CPU or memory cap may only fit a smaller task.
export function hasStandardTaskAccess(me: Me, now = Date.now()) {
  return (me.usage.limits.gpu_standard ?? 0) > 0 || me.grants.some(g =>
    g.spec.gpu_scope === 'tier_extra' && trainingGrant(g, me.subject.coder_user_id, 1000, 2 ** 31, now))
}

// Direct navigation, not an authorization decision. A Job needs at least
// one T4, 1 CPU, 2 GiB and a grant independent of any interactive workspace.
export function canUseTrainingGrant(me: Me, grant: Grant, now = Date.now()) {
  if (grant.remaining_cards != null && !(grant.remaining_cards > 0)) return false
  if (grant.spec.gpu_scope === 'tier' && (me.usage.limits.gpu_standard ?? 0) < 1) return false
  return ['cpu', trainingPool].every(id => me.pools.some(p => p.id === id && p.open)) &&
    trainingGrant(grant, me.subject.coder_user_id, 1000, 2 ** 31, now)
}

function trainingGrant(g: Grant, owner: string, cpu: number, bytes: number, now: number) {
  if (g.subject_id !== owner || g.state !== 'ACTIVE' || g.spec.pool !== trainingPool ||
      g.workspace_id || g.revoked_at || !(Date.parse(g.valid_from) <= now && Date.parse(g.valid_until) > now) ||
      !(g.spec.max_concurrent > 0 && g.uses_consumed < g.spec.max_uses)) return false
  const max = g.spec.max_spec
  if (max.gpu_standard < 1 || max.gpu_premium > 0) return false
  if (g.spec.gpu_scope === 'tier_extra' || g.spec.gpu_scope === 'tier') return true
  return grantGPUType(g) === 'tesla-t4-16gb' && max.cpu_millicores >= cpu && max.memory_bytes >= bytes
}

// This is a queue estimate. The scheduler rechecks grants and reservations at both dispatches.
export function trainingCapacity(me: Me, draft: TrainingDraft, now = Date.now()) {
  const { limits, effective, usage, reserved } = me.usage
  const cpu = draft.cpu * 1000
  const bytes = draft.memory_gib * 2 ** 30
  const baseCards = limits.gpu_standard ?? 0
  const used = (usage.gpu_standard ?? 0) + (reserved.gpu_standard ?? 0)
  const baseAvailable = baseCards > used && (effective.gpu_standard ?? 0) > 0
  const grants = me.grants.filter(g=>trainingGrant(g,me.subject.coder_user_id,cpu,bytes,now))
  // A tier grant is bounded by the account ceiling. Extra and older model-specific
  // grants add headroom. A grant attached to a workspace never covers a Job.
  const addition = grants.find(g => g.spec.gpu_scope !== 'tier')
  const legacy = grants.find(g => !['tier','tier_extra'].includes(g.spec.gpu_scope || ''))
  const needsGrant = baseCards < 1 && !addition
  const cpuLimit = limits.cpu_millicores ?? 0
  const memoryLimit = limits.memory_bytes ?? 0
  const lowQuota = cpuLimit < 500 || memoryLimit < 512 * 2 ** 20 ||
    (!legacy && (cpu > cpuLimit || bytes > memoryLimit))
  const waiting: string[] = []
  if ((effective.cpu_millicores ?? 0) < (legacy ? 500 : cpu)) waiting.push('CPU')
  if ((effective.memory_bytes ?? 0) < (legacy ? 512 * 2 ** 20 : bytes)) waiting.push('内存')
  if (!baseAvailable && used >= baseCards + (addition?.spec.max_spec.gpu_standard ?? 0)) waiting.push('GPU')
  const dependsOn = !baseAvailable ? addition : lowQuota || cpu > cpuLimit || bytes > memoryLimit ? legacy : undefined
  return { needsGrant, lowQuota, waiting, expires:dependsOn?.valid_until }
}
