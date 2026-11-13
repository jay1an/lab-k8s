import { LiveApi } from './client'
import type { PortalApi } from './client'
import { createFixtureApi, PERSONAS, type Persona } from './fixtures'

export interface PortalEnv {
  mode: 'live' | 'fixture'
  persona: Persona | null
}

/**
 * Fixture mode is opt-in only: either `?mode=fixture` in the preview URL or a
 * build-time VITE_PORTAL_MODE=fixture. A live build can never silently fall
 * back to fixtures after an API error.
 */
export function readPortalEnv(search: string = window.location.search): PortalEnv {
  const params = new URLSearchParams(search)
  const param = params.get('mode')
  const buildMode = import.meta.env.VITE_PORTAL_MODE
  const mode: PortalEnv['mode'] = param === 'fixture' ? 'fixture' : param === 'live' ? 'live' : buildMode === 'fixture' ? 'fixture' : 'live'
  const requested = params.get('persona')
  const persona = PERSONAS.includes(requested as Persona) ? (requested as Persona) : mode === 'fixture' ? 'basic' : null
  return { mode, persona }
}

export function createPortalApi(env: PortalEnv): PortalApi {
  if (env.mode === 'fixture') return createFixtureApi(env.persona ?? 'basic')
  return new LiveApi()
}

export { ApiError } from './client'
export type { PortalApi, ApiMode } from './client'
