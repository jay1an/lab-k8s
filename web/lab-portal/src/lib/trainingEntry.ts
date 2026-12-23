import { prefilled, trainingSpec } from './trainingInput'
import type { TrainingDraft } from './trainingInput'

const slot = 'lab-portal.training-entry'
const ttl = 10 * 60_000
const validId = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/

// The link from the terminal is a fragment, not part of the login request.
// Only a one-use correlation ID crosses the redirect. Never save free-form
// fields, unknown JSON keys, an edited form, or an invalid terminal link.
export function clearTrainingEntry() {
  try { sessionStorage.removeItem(slot) } catch { /* private windows can disable storage */ }
}

export function rememberTrainingEntry(id: string, hash: string) {
  clearTrainingEntry()
  if (!validId.test(id)) return
  try {
    const spec = trainingSpec(prefilled(hash, ''), '')
    const bytes = new TextEncoder().encode(JSON.stringify(spec))
    const canonical = '#train=' + btoa(String.fromCharCode(...bytes))
    if (canonical.length > 14000) return
    sessionStorage.setItem(slot, JSON.stringify({ id, hash: canonical, saved: Date.now() }))
  } catch { /* login still works, with explicit recovery on the destination page */ }
}

// A read has no side effects. React may render twice before committing.
export function readTrainingEntry(id: string, user: string): TrainingDraft | null {
  try {
    const row = JSON.parse(sessionStorage.getItem(slot) ?? 'null')
    if (!validId.test(id) || row?.id !== id || !Number.isSafeInteger(row.saved) ||
        Date.now() - row.saved < 0 || Date.now() - row.saved > ttl || typeof row.hash !== 'string') return null
    return prefilled(row.hash, user)
  } catch { return null }
}
