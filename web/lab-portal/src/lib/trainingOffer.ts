import type { Me } from '../api/types'
import type { TrainingCapabilities, TrainingTier } from '../api/training'
import { hasTaskAccess, poolFor, type RunChoice } from './trainingCapacity'
import { validProfile } from './trainingHardware'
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
