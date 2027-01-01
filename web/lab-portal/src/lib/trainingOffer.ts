import type { Me } from '../api/types'
import type { TrainingCapabilities, TrainingTier } from '../api/training'
import { hasTaskAccess, poolFor, type RunChoice } from './trainingCapacity'
import { matchesGPU, pairBudget, pairCounts, validProfile } from './trainingHardware'
import { initialDraft, type TrainingDraft } from './trainingInput'

type Profiles = TrainingCapabilities['profiles']

// A GPU-only approval cannot add the CPU and RAM needed by two Pods.
// Compare account limits, not the current free balance. A busy user can queue.
type Capacity = { usage: Pick<Me['usage'], 'limits'> }
export function fitsPair(me: Capacity) {
  const { cpu_millicores, memory_bytes } = me.usage.limits
  return (cpu_millicores ?? 0) >= 2000 && (memory_bytes ?? 0) >= 4 * 2 ** 30
}

export const pairMinimum = '双机训练至少需要 2 核 CPU 和 4 GiB 内存。'

export function cardChoices(profiles: Profiles, tier: TrainingTier, me?: Capacity) {
  if (profiles === undefined) return tier === 'standard' ? [1] : []
  const pool = profiles.filter(p => validProfile(p) && p.gpu_tier === tier)
  const max = Math.max(0, ...pool.map(p => p.max_cards))
  const singles = Array.from({ length: max }, (_, i) => i + 1)
  if (me && !fitsPair(me)) return singles
  return [...new Set([...singles, ...pairCounts(pool)])].sort((a, b) => a - b)
}

// Limits describe what one task can use, even when every device is busy.
export function cardLimit(profiles: Profiles, tier: TrainingTier) {
  return Math.max(0, ...cardChoices(profiles, tier))
}

export function taskLink({ tier, cards, minutes }: RunChoice) {
  return { to: '/training/new', state: { requestedRun: { tier, cards, minutes } } }
}

// History is a hint. Recheck the current pool, image and access before
// pre-filling a blank form. Never copy user-supplied paths, flags or commands.
export function requestedRun(me: Me, profiles: Profiles, hint: unknown): TrainingDraft | null {
  if (!hint || typeof hint !== 'object') return null
  const { tier, cards, minutes } = hint as RunChoice
  if (
    (tier !== 'standard' && tier !== 'premium') ||
    !Number.isInteger(cards) ||
    cards < 1 ||
    !cardChoices(profiles, tier, me).includes(cards) ||
    !Number.isInteger(minutes) ||
    minutes < 1 ||
    minutes > 1440 ||
    !['cpu', poolFor(tier)].every((id) => me.pools.some((p) => p.id === id && p.open)) ||
    !hasTaskAccess(me, cards, tier, minutes)
  )
    return null
  const draft = { ...initialDraft, minutes }
  if (!profiles) return draft
  const pool = profiles.filter(p => validProfile(p) && p.gpu_tier === tier)
  const selected = pool.find(p => p.max_cards >= cards) ?? pool.find(p => pairCounts([p]).includes(cards))
  if (!selected) return null
  const group = selected.max_cards < cards ? { node_count: 2 as const, launcher: 'torchrun' as const,
    ...pairBudget(draft, cards, me.usage.limits.memory_bytes) } : {}
  return { ...draft, gpu_tier: tier, gpu_count: cards, environment: selected.environment, ...group }
}

// Only apply a compatible card count and duration. Changing a count
// invalidates an old launcher; keep the rest of the project exactly as typed.
export function runFields(draft: TrainingDraft, profiles: Profiles, offer?: RunChoice | null) {
  if (!offer || draft.example || (draft.gpu_tier ?? 'standard') !== offer.tier) return null
  const { cards, minutes } = offer
  if (
    !Number.isInteger(cards) ||
    cards < 1 ||
    !cardChoices(profiles, offer.tier).includes(cards) ||
    !Number.isInteger(minutes) ||
    minutes < 1 ||
    minutes > 1440
  )
    return null
  const next = {
    gpu_count: cards > 1 ? cards : undefined,
    minutes,
    launcher: cards === (draft.gpu_count ?? 1) ? draft.launcher : undefined,
  }
  if (profiles) {
    const first = profiles.find((p) => validProfile(p) && p.gpu_tier === offer.tier)
    const hardware = { ...draft, ...next, environment: draft.environment ?? first?.environment }
    const allowed = (node_count: 1 | 2) => profiles.some(p => validProfile(p) && matchesGPU(p, { ...hardware, node_count }))
    if (allowed(2) && (draft.node_count === 2 || !allowed(1))) {
      return { ...next, node_count: 2 as const, launcher: 'torchrun' as const }
    }
    if (!allowed(1)) return null
    if (draft.node_count === 2) return { ...next, node_count: undefined }
  }
  return next
}
