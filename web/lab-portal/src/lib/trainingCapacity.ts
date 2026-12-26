import { grantGPUType } from '../api/gpu'
import type { Grant, Me } from '../api/types'
import type { TrainingTier, TrainingSpec } from '../api/training'
import { initialDraft, type TrainingDraft } from './trainingInput'

export interface RunChoice {
  tier: TrainingTier
  cards: number
  minutes: number
}

export const trainingPool = 'gpu-standard'
export const poolFor = (tier: TrainingTier = 'standard') => tier === 'premium' ? 'gpu-premium' : trainingPool
const fieldFor = (tier: TrainingTier = 'standard') => tier === 'premium' ? 'gpu_premium' : 'gpu_standard'

export function trainingApplication(tier: TrainingTier = 'standard') {
  return '/requests/new?pool=' + poolFor(tier) + '&for=training'
}

// Only hardware and duration cross tabs. Never send a path or command in the URL.
export function trainingRequest(minutes = 60, cards = 1, tier: TrainingTier = 'standard') {
  const duration = Number.isInteger(minutes) && minutes >= 1 && minutes <= 1440 ? minutes : 60
  return trainingApplication(tier) + '&minutes=' + duration + (cards > 1 ? '&cards=' + cards : '')
}

function directCards(me: Me, tier: TrainingTier, minutes: number) {
  const allowance = me.training_allowance
  if (!allowance) return me.usage.limits[fieldFor(tier)] ?? 0
  return tier === 'standard' && minutes <= allowance.max_minutes ? allowance.standard_cards : 0
}

function trainingGrant(g: Grant, me: Me, now: number, minutes: number, tier: TrainingTier, count: number,
                       cpu: number, bytes: number, type?: string) {
  const scope = g.spec.gpu_scope
  if (g.subject_id !== me.subject.coder_user_id || g.state !== 'ACTIVE' || g.spec.pool !== poolFor(tier) ||
      g.workspace_id || g.revoked_at || !(Date.parse(g.valid_from) <= now && Date.parse(g.valid_until) > now) ||
      !(g.spec.max_concurrent > 0 && g.uses_consumed < g.spec.max_uses)) return false
  const max = g.spec.max_spec
  const cards = max[fieldFor(tier)]
  if (cards < 1 || (tier === 'premium' ? max.gpu_standard : max.gpu_premium) > 0) return false
  if (scope === 'training') return !g.dispatched_at && cards >= count && (g.run_seconds ?? 0) >= minutes * 60
  if (me.training_allowance || Date.parse(g.valid_until) < now + minutes * 60000) return false
  const direct = directCards(me, tier, minutes)
  if (scope === 'tier_extra') return direct + cards >= count
  if (scope === 'tier') return direct >= count && cards >= count
  return cards >= count && grantGPUType(g) === (type ?? 'tesla-t4-16gb') &&
    max.cpu_millicores >= cpu && max.memory_bytes >= bytes
}

export function hasTaskAccess(me: Me, cards: number, tier: TrainingTier, minutes: number, now = Date.now()) {
  return directCards(me, tier, minutes) >= cards ||
    me.grants.some(g => trainingGrant(g, me, now, minutes, tier, cards, 1000, 2 ** 31))
}

// The period for starting an approved job is separate from its execution
// budget. Fit a blank form to an existing approval before asking for another.
// Explicit terminal links, reruns and unsent edits never use this default.
export function newTrainingDraft(me: Me, now = Date.now()): TrainingDraft {
  if (hasTaskAccess(me, 1, 'standard', initialDraft.minutes, now)) return initialDraft
  let minutes = 0
  for (const grant of me.grants) {
    if (grant.spec.pool !== trainingPool || grant.spec.gpu_scope !== 'training' || !canUseTrainingGrant(me, grant, now)) continue
    const seconds = grant.run_seconds ?? 0
    if (Number.isFinite(seconds)) minutes = Math.max(minutes, Math.floor(seconds / 60))
  }
  const capped = Math.min(initialDraft.minutes, minutes)
  return capped >= 1 && hasTaskAccess(me, 1, 'standard', capped, now)
    ? { ...initialDraft, minutes: capped } : initialDraft
}

export function canUseTrainingGrant(me: Me, grant: Grant, now = Date.now()) {
  if (grant.remaining_cards != null && !(grant.remaining_cards > 0)) return false
  const tier = grant.spec.pool === 'gpu-premium' ? 'premium' : 'standard'
  return ['cpu', poolFor(tier)].every(id => me.pools.some(p => p.id === id && p.open)) &&
    trainingGrant(grant, me, now, 1, tier, 1, 1000, 2 ** 31)
}

// An approval link carries no file paths, commands or authorizations. A
// history entry can only express a preference for a grant in the current
// account snapshot. Recheck before display, confirmation and submission.
export function grantTaskLink(grant: Grant) {
  return { to: '/training/new', state: grant.spec.gpu_scope === 'training' ? { selectedApproval: grant.id } : null }
}

export function approvedRun(me: Me, id?: string, now = Date.now()) {
  if (!id) return null
  const grant = me.grants.find(g => g.id === id && g.spec.gpu_scope === 'training')
  if (!grant || !canUseTrainingGrant(me, grant, now)) return null
  const tier: TrainingTier = grant.spec.pool === 'gpu-premium' ? 'premium' : 'standard'
  const cards = grant.spec.max_spec[fieldFor(tier)]
  const minutes = Math.floor((grant.run_seconds ?? 0) / 60)
  if (!Number.isInteger(cards) || cards < 1 || cards > 8 ||
    !Number.isInteger(minutes) || minutes < 1 || minutes > 1440) return null
  return { cards, minutes, tier }
}

export function fitApproval(draft: TrainingDraft, approved: RunChoice) {
  // Only fill a blank form or adjust these fields on an explicit click.
  // A different card count can invalidate a previous torchrun launcher.
  return {
    ...(approved.tier !== (draft.gpu_tier ?? 'standard') ?
      {gpu_tier:approved.tier, gpu_type_id:undefined, environment:undefined, min_gpu_memory_gib:undefined} : {}),
    minutes: approved.minutes,
    gpu_count: approved.cards > 1 ? approved.cards : undefined,
    launcher: approved.cards === draft.gpu_count ? draft.launcher : undefined,
  }
}

// Policy repeats the decision under the owner lock. Training approvals specify
// total cards for one run and do not stack with shared or temporary allowances.
export function trainingCapacity(me: Me, draft: TrainingDraft | TrainingSpec, preferred?: string, now = Date.now()) {
  const { limits, effective, usage, reserved } = me.usage
  const cpu = draft.cpu * 1000
  const bytes = draft.memory_gib * 2 ** 30
  const tier = draft.gpu_tier ?? 'standard'
  const key = fieldFor(tier)
  const count = draft.gpu_count ?? 1
  const minutes = draft.minutes
  const base = directCards(me, tier, minutes)
  const used = (usage[key] ?? 0) + (reserved[key] ?? 0)
  const grants = me.grants.filter(g => trainingGrant(g, me, now, minutes, tier, count, cpu, bytes, draft.gpu_type_id))
  const fixed = grants.find(g => g.spec.gpu_scope === 'tier_extra')
  const legacy = grants.find(g => !['training', 'tier', 'tier_extra'].includes(g.spec.gpu_scope || ''))
  // Keep a larger approval available for distributed training. A busy
  // workspace is a queue wait, never a reason to spend a single-use grant.
  const job = base >= count ? undefined : grants.filter(g => g.spec.gpu_scope === 'training' && (!preferred || g.id === preferred))
    .sort((a, b) => a.spec.max_spec[key] - b.spec.max_spec[key] ||
      Date.parse(a.valid_until) - Date.parse(b.valid_until) || a.id.localeCompare(b.id))[0]
  const cpuLimit = limits.cpu_millicores ?? 0
  const memoryLimit = limits.memory_bytes ?? 0
  const needsLegacy = cpu > cpuLimit || bytes > memoryLimit
  const lowQuota = cpuLimit < 500 || memoryLimit < 512 * 2 ** 20 || (!legacy && needsLegacy)
  const addition = needsLegacy ? legacy : fixed ?? legacy ?? job
  const ceiling = addition?.spec.gpu_scope === 'training' ? addition.spec.max_spec[key] :
    base + (addition?.spec.max_spec[key] ?? 0)
  const needsGrant = base < count && !fixed && !legacy && !job
  const waiting: string[] = []
  if ((effective.cpu_millicores ?? 0) < (legacy ? 500 : cpu)) waiting.push('CPU')
  if ((effective.memory_bytes ?? 0) < (legacy ? 512 * 2 ** 20 : bytes)) waiting.push('内存')
  if (used + count > ceiling) waiting.push('GPU')
  const grant = used + count > base || needsLegacy ? addition : undefined
  const single = grant?.spec.gpu_scope === 'training'
  return { needsGrant, lowQuota, waiting, approval: single ? grant : undefined, expires: single ? undefined : grant?.valid_until,
    startBy: single ? grant?.valid_until : undefined }
}
