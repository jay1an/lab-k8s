import { LiveApi } from './client'
import type { PortalApi } from './client'
import { createFixtureApi, PERSONAS, type Persona } from './fixtures'

export interface PortalEnv {
  mode: 'live' | 'fixture'
  persona: Persona | null
}

interface StoredEnv {
  mode: 'live' | 'fixture'
  persona: Persona | null
}

const STORAGE_KEY = 'lab-portal.preview'

function isPersona(value: string | null): value is Persona {
  return value !== null && PERSONAS.includes(value as Persona)
}

function readStored(): StoredEnv | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<StoredEnv>
    if (parsed.mode !== 'fixture' && parsed.mode !== 'live') return null
    return { mode: parsed.mode, persona: isPersona(parsed.persona ?? null) ? (parsed.persona as Persona) : null }
  } catch {
    return null
  }
}

function store(env: StoredEnv): void {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(env))
  } catch {
    // Session storage can be unavailable in hardened browsers; preview mode
    // still works for the current page, it just will not survive navigation.
  }
}

/**
 * Fixture mode is opt-in only. An explicit `?mode=` wins and is remembered for
 * the rest of the browsing session, so preview navigation and refresh keep the
 * selected persona. A live build never falls back to fixtures after an API
 * error: persistence only restores an explicitly chosen demo mode.
 */
export function readPortalEnv(search: string = window.location.search): PortalEnv {
  const params = new URLSearchParams(search)
  const explicitMode = params.get('mode')
  const explicitPersona = params.get('persona')
  const buildMode = import.meta.env.VITE_PORTAL_MODE

  if (explicitMode === 'fixture' || (explicitMode === null && isPersona(explicitPersona))) {
    const env: PortalEnv = { mode: 'fixture', persona: isPersona(explicitPersona) ? explicitPersona : 'basic' }
    store(env)
    return env
  }

  if (explicitMode === 'live') {
    const env: PortalEnv = { mode: 'live', persona: null }
    store(env)
    return env
  }

  const stored = readStored()
  if (stored) return stored

  if (buildMode === 'fixture') return { mode: 'fixture', persona: 'basic' }
  return { mode: 'live', persona: null }
}

export function createPortalApi(env: PortalEnv): PortalApi {
  if (env.mode === 'fixture') return createFixtureApi(env.persona ?? 'basic')
  return new LiveApi()
}

/** Used by tests and by the preview switcher. */
export function clearPreviewMode(): void {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    // ignore
  }
}

export { ApiError } from './client'
export type { PortalApi, ApiMode } from './client'
