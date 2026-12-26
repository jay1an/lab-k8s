import type { Me } from '../api/types'
import type { TrainingCapabilities, TrainingTier } from '../api/training'
import { hasTaskAccess, poolFor, type RunChoice } from './trainingCapacity'
import { matchesGPU, validProfile } from './trainingHardware'
import { initialDraft, type TrainingDraft } from './trainingInput'

type Profiles = TrainingCapabilities['profiles']

// Limits describe what one task can use, even when every device is busy.
export function cardLimit(profiles: Profiles, tier: TrainingTier) {
  if (profiles === undefined) return tier === 'standard' ? 1 : 0
  return Math.max(0, ...profiles.filter((p) => validProfile(p) && p.gpu_tier === tier).map((p) => p.max_cards))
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
    cards > cardLimit(profiles, tier) ||
    !Number.isInteger(minutes) ||
    minutes < 1 ||
    minutes > 1440 ||
    !['cpu', poolFor(tier)].every((id) => me.pools.some((p) => p.id === id && p.open)) ||
    !hasTaskAccess(me, cards, tier, minutes)
  )
    return null
  const draft = { ...initialDraft, minutes }
  if (!profiles) return draft
  const selected = profiles.find((p) => validProfile(p) && p.gpu_tier === tier && p.max_cards >= cards)
  if (!selected) return null
  return { ...draft, gpu_tier: tier, gpu_count: cards, environment: selected.environment }
}

// Only apply a compatible card count and duration. Changing a count
// invalidates an old launcher; keep the rest of the project exactly as typed.
export function runFields(draft: TrainingDraft, profiles: Profiles, offer?: RunChoice | null) {
  if (!offer || draft.example || (draft.gpu_tier ?? 'standard') !== offer.tier) return null
  const { cards, minutes } = offer
  if (
    !Number.isInteger(cards) ||
    cards < 1 ||
    cards > cardLimit(profiles, offer.tier) ||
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
    if (!profiles.some((p) => validProfile(p) && matchesGPU(p, hardware))) return null
  }
  return next
}
