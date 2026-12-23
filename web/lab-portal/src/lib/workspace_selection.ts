import type { WorkspaceImage } from '../api/environments'
import { matchesChoice, type WorkspaceChoice, type WorkspacePool } from './workspace_catalog'

type SelectionProblem = 'unavailable' | 'intent-missing' | 'intent-model' | 'intent-count'

export interface WorkspaceSelection {
  value: string
  problem: SelectionProblem | null
}

export function selectEnvironment(value = ''): WorkspaceSelection {
  return { value, problem: null }
}

function requireChoice(problem: SelectionProblem): WorkspaceSelection {
  return { value: '', problem }
}

/** Refresh preserves a valid choice. A removed template requires a new decision,
 * even if the server offers a different default on the next refresh. */
export function reconcileSelection(
  previous: WorkspaceSelection,
  available: WorkspaceChoice[],
  hardwareChanged: boolean,
): WorkspaceSelection {
  if (previous.value && available.some(choice => choice.value === previous.value)) return previous
  if (!hardwareChanged && (previous.value || previous.problem)) return requireChoice('unavailable')

  const official = available.filter(choice => choice.kind === 'official')
  const candidates = official.length ? official : available
  if (candidates.length === 1) return selectEnvironment(candidates[0].value)
  const defaults = candidates.filter(choice => choice.default)
  return selectEnvironment(defaults.length === 1 ? defaults[0].value : '')
}

/** A link pins a particular image. Never substitute the default for a missing
 * image, incompatible model or unsupported number of cards. */
export function selectionFromLink({
  image, pool, modelId, cards, choices,
}: {
  image: WorkspaceImage | null
  pool: WorkspacePool
  modelId: string
  cards: number
  choices: WorkspaceChoice[]
}): WorkspaceSelection {
  if (!image || image.pool !== pool) return requireChoice('intent-missing')
  if (pool !== 'cpu' && (!modelId || !image.gpu_type_ids.includes(modelId))) return requireChoice('intent-model')

  const target = choices.find(choice => matchesChoice(choice, image))
  if (!target) return requireChoice('intent-missing')
  if (pool !== 'cpu' && target.maxGpuCards < cards) return requireChoice('intent-count')
  return selectEnvironment(target.value)
}
