import type { Grant } from '../api/types'

/** Classify the owner's grant before considering hardware or a workspace.
 * Don't activate a scheduled record locally while waiting for a refresh. */
export function grantWindow(grant: Grant, owner: string, now: number) {
  if (grant.revoked_at != null || (grant.subject_id != null && grant.subject_id !== owner)) return 'none'
  if (!['ACTIVE', 'SCHEDULED', 'EXPIRED'].includes(grant.state)) return 'none'
  const from = Date.parse(grant.valid_from)
  const until = Date.parse(grant.valid_until)
  if (!grant.subject_id || !(from < until)) return 'incomplete'
  if (grant.state === 'EXPIRED' || until <= now) return 'expired'
  const { max_concurrent, max_uses } = grant.spec
  const used = grant.uses_consumed
  if (![max_concurrent, max_uses, used].every(Number.isSafeInteger) || used < 0) return 'incomplete'
  if (max_concurrent <= 0 || used >= max_uses) return 'none'
  return grant.state === 'SCHEDULED' || now < from ? 'planned' : 'active'
}
