import { LiveApi } from './client'
import type { PortalApi } from './client'
import { FIXTURE_ALLOWED } from '../lib/environment'

export type Persona = 'basic' | 'gpu' | 'advanced' | 'admin' | 'onboarding'
export type ResourceScenario =
  | 'fresh'
  | 'degraded'
  | 'unknown'
  | 'unsafe'
  | 'expired'
  | 'expired-failing'
  | 'failing'
  | 'session'
  | 'stopped'

export const PERSONAS: Persona[] = ['basic', 'gpu', 'advanced', 'admin', 'onboarding']
export const RESOURCE_SCENARIOS: ResourceScenario[] = [
  'fresh',
  'degraded',
  'unknown',
  'unsafe',
  'expired',
  'expired-failing',
  'failing',
  'session',
  'stopped',
]

export interface PortalEnv {
  mode: 'live' | 'fixture'
  persona: Persona | null
  scenario: ResourceScenario
}

interface StoredEnv {
  mode: 'live' | 'fixture'
  persona: Persona | null
  scenario: ResourceScenario
}

const STORAGE_KEY = 'lab-portal.preview'

function isPersona(value: string | null): value is Persona {
  return value !== null && PERSONAS.includes(value as Persona)
}

function isScenario(value: string | null): value is ResourceScenario {
  return value !== null && RESOURCE_SCENARIOS.includes(value as ResourceScenario)
}

function readStored(): StoredEnv | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<StoredEnv>
    if (parsed.mode !== 'fixture' && parsed.mode !== 'live') return null
    return {
      mode: parsed.mode,
      persona: isPersona(parsed.persona ?? null) ? (parsed.persona as Persona) : null,
      scenario: isScenario(parsed.scenario ?? null) ? (parsed.scenario as ResourceScenario) : 'fresh',
    }
  } catch {
    return null
  }
}

function store(env: StoredEnv): void {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(env))
  } catch {
    // 会话存储可能被禁用；预览模式仍对当前页面有效。
  }
}

/**
 * 正式候选构建（VITE_ALLOW_FIXTURE!=true）完全忽略 `?mode=fixture`，
 * 显式演示参数也不会生成假账号或假成功。评审/演示构建可显式开启。
 */
export function readPortalEnv(search: string = window.location.search): PortalEnv {
  if (!FIXTURE_ALLOWED) {
    const env: PortalEnv = { mode: 'live', persona: null, scenario: 'fresh' }
    store(env)
    return env
  }

  const params = new URLSearchParams(search)
  const explicitMode = params.get('mode')
  const explicitPersona = params.get('persona')
  const explicitScenario = params.get('scenario')
  const buildMode = import.meta.env.VITE_PORTAL_MODE

  if (explicitMode === 'fixture' || (explicitMode === null && isPersona(explicitPersona))) {
    const env: PortalEnv = {
      mode: 'fixture',
      persona: isPersona(explicitPersona) ? explicitPersona : 'basic',
      scenario: isScenario(explicitScenario) ? explicitScenario : 'fresh',
    }
    store(env)
    return env
  }

  if (explicitMode === 'live') {
    const env: PortalEnv = { mode: 'live', persona: null, scenario: 'fresh' }
    store(env)
    return env
  }

  const stored = readStored()
  if (stored) return stored

  if (buildMode === 'fixture') return { mode: 'fixture', persona: 'basic', scenario: 'fresh' }
  return { mode: 'live', persona: null, scenario: 'fresh' }
}

/**
 * 演示适配器按需动态导入：正式构建中该分支被常量折叠，合成数据不会进入
 * 生产 bundle，也不会在接口失败时被回退使用。
 */
export async function createPortalApi(env: PortalEnv): Promise<PortalApi> {
  if (env.mode === 'fixture') {
    if (!FIXTURE_ALLOWED) throw new Error('演示模式在当前构建中不可用')
    const { createFixtureApi } = await import('./fixtures')
    return createFixtureApi(env.persona ?? 'basic', env.scenario)
  }
  return new LiveApi()
}

export function clearPreviewMode(): void {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    // ignore
  }
}

export { ApiError } from './client'
export type { PortalApi, ApiMode } from './client'
