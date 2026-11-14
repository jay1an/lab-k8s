/**
 * 受控的公开链接配置。
 *
 * 正式环境从部署配置读取（非敏感公开值）：
 *   VITE_CODER_ACCESS_URL   例如 https://coder.lab.internal[:8443]
 *   VITE_CODER_APP_HOSTNAME 例如 *.apps.lab.internal
 *
 * 信任根只来自这份配置，不从响应里的 URL 推导。演示配置只在显式 fixture
 * 模式或测试环境使用，绝不进入 live 默认。
 */
export interface LinkPolicy {
  accessUrl: string
  appHostname: string
}

const DEMO_POLICY: LinkPolicy = {
  accessUrl: 'https://coder.example.invalid',
  appHostname: 'apps.example.invalid',
}

export function resolveLinkPolicy(mode?: 'live' | 'fixture'): LinkPolicy | null {
  if (mode === 'fixture') return DEMO_POLICY

  const accessUrl = import.meta.env.VITE_CODER_ACCESS_URL as string | undefined
  const appHostname = import.meta.env.VITE_CODER_APP_HOSTNAME as string | undefined
  if (accessUrl && appHostname) return { accessUrl, appHostname }

  // Vitest 环境没有部署配置；仅测试进程回退到演示信任根。
  if (import.meta.env.MODE === 'test') return DEMO_POLICY
  return null
}

export const DEMO_LINK_POLICY = DEMO_POLICY
