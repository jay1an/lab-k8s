/**
 * 受控的公开链接配置，与 W2/W3 使用同一组公开值：
 *   VITE_CODER_ACCESS_URL   主站 origin（可含显式端口）
 *   VITE_CODER_APP_HOSTNAME app wildcard，必须形如 *.apps.example
 *
 * 主站只接受该 origin（端口严格匹配），应用只接受 wildcard 的子域，
 * 且应用端口只能是默认 443。演示配置只用于显式 fixture 或测试环境。
 */
export interface LinkPolicy {
  accessUrl: string
  appHostname: string
}

const DEMO_POLICY: LinkPolicy = {
  accessUrl: 'https://coder.example.invalid',
  appHostname: '*.apps.example.invalid',
}

function parseAccess(raw: string | undefined): URL | null {
  if (!raw) return null
  let url: URL
  try {
    url = new URL(raw)
  } catch {
    return null
  }
  if (url.protocol !== 'https:') return null
  if (url.username || url.password) return null
  if (url.search || url.hash) return null
  if (url.pathname !== '/' && url.pathname !== '') return null
  if (!url.hostname) return null
  return url
}

function validAppWildcard(raw: string | undefined): string | null {
  if (!raw) return null
  const value = raw.trim().toLowerCase()
  if (!value.startsWith('*.')) return null
  const base = value.slice(2)
  if (!base || base.includes('/') || base.includes(':') || base.includes('*')) return null
  return base
}

export function resolveLinkPolicy(mode?: 'live' | 'fixture'): LinkPolicy | null {
  if (mode === 'fixture') return DEMO_POLICY

  const accessUrl = import.meta.env.VITE_CODER_ACCESS_URL as string | undefined
  const appHostname = import.meta.env.VITE_CODER_APP_HOSTNAME as string | undefined
  if (parseAccess(accessUrl) && validAppWildcard(appHostname)) {
    return { accessUrl: accessUrl!, appHostname: appHostname! }
  }

  // Vitest 环境没有部署配置；仅测试进程回退到演示信任根。
  if (import.meta.env.MODE === 'test') return DEMO_POLICY
  return null
}

export const DEMO_LINK_POLICY = DEMO_POLICY
