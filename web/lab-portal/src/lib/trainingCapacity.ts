import { grantGPUType } from '../api/gpu'
import type { Grant, Me } from '../api/types'
import type { TrainingDraft } from './trainingInput'

function trainingGrant(g: Grant, owner: string, cpu: number, bytes: number, now: number) {
  if (g.subject_id !== owner || g.state !== 'ACTIVE' || g.spec.pool !== 'gpu-standard' ||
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
