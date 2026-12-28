import { ApiError } from '../client'
import type { AccessRequest, AdminUser, AuditEvent, Grant, Me, ResourceSpec } from '../types'

// Matches the time-bound tier grants issued by store.requestedGrant.
export const TIER_USES = 2 ** 30

// Fixture identifiers are synthetic but still canonical UUIDs with a stable,
// varied prefix so lists and detail pages are distinguishable in previews.
const SUBSTITUTE: Record<string, string> = { g: 'a', r: 'b', w: 'c', a: 'd', e: 'e', f: 'f' }
export function UUID(suffix: string): string {
  const hex = suffix
    .replace(/[^0-9a-f]/g, (char) => SUBSTITUTE[char] ?? 'f')
    .slice(-12)
    .padStart(12, '0')
  let hash = 0x811c9dc5
  for (const char of suffix) {
    hash ^= char.charCodeAt(0)
    hash = Math.imul(hash, 0x01000193) >>> 0
  }
  const head = hash.toString(16).padStart(8, '0')
  return `${head}-4b7e-4c1a-9f3d-${hex}`
}
export const at = (hoursFromNow: number): string => new Date(Date.now() + hoursFromNow * 3_600_000).toISOString()

export const defaultSpec = (overrides: Partial<ResourceSpec> = {}): ResourceSpec => ({
  cpu_millicores: 2000,
  memory_bytes: 8 * 1024 ** 3,
  gpu_standard: 0,
  gpu_premium: 0,
  ...overrides,
})

export function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

export function sleep(ms = 180): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

export function fail(
  status: number,
  code: ApiError['code'],
  message: string,
  details?: Record<string, unknown>,
): never {
  throw new ApiError({ status, code, message, details, retryable: status >= 500 })
}

export interface PreviewState {
  me: Me
  requests: AccessRequest[]
  grants: Grant[]
  users: AdminUser[]
  audit: AuditEvent[]
}

export function requireAdmin(state: PreviewState) {
  if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
}

// Time and identity are applied at read time. Never share an administrator's
// complete list with the personal page or hold a second copy of a grant.
export function grantsFor(state: PreviewState, owner: string | undefined): Grant[] {
  const now = Date.now()
  return state.grants
    .filter((g) => owner === undefined || g.subject_id === owner)
    .map((g) => ({
      ...g,
      state: grantState(g, now),
    }))
}

function grantState(g: Grant, now: number): Grant['state'] {
  if (g.revoked_at != null || g.state === 'REVOKED') return 'REVOKED'
  if (g.spec.gpu_scope === 'training' && g.run_deadline) return 'IN_USE'
  if (Date.parse(g.valid_from) > now) return 'SCHEDULED'
  if (Date.parse(g.valid_until) <= now) return 'EXPIRED'
  return g.uses_consumed >= g.spec.max_uses ? 'EXHAUSTED' : 'ACTIVE'
}
