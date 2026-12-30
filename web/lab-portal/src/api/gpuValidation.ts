import type { components } from './credits-schema'

export const count = (n: number) => Number.isSafeInteger(n) && n >= 0
export const time = (v: string) => typeof v === 'string' && Number.isFinite(Date.parse(v))
export const optionalTime = (v: string | null) => v === null || time(v)
export function validUser(v: components['schemas']['GPUUser']) {
  return typeof v?.username === 'string' && !!v.username.trim() && typeof v.display_name === 'string'
}
