import type { ConnectionKind, WorkspaceConnections } from '../api/resources-types'
import type { LinkPolicy } from './linkPolicy'

/** 主站端口严格匹配：配置 8443 时不允许默认 443。 */
function mainPortMatches(got: string, want: string): boolean {
  if (want === '' || want === '443') return got === '' || got === '443'
  return got === want
}

/**
 * 只允许受控配置内的 https 链接：
 * - 主站：host + 显式端口必须与 AccessURL 完全一致；
 * - 应用：app wildcard 的子域（不含裸域），且只能是默认 443；
 * - 拒绝凭据、非 https、javascript/data/file 等。
 */
export function safeCoderHref(href: string | null | undefined, policy: LinkPolicy | null): string | null {
  if (!href || !policy) return null
  let target: URL
  let access: URL
  try {
    target = new URL(href)
    access = new URL(policy.accessUrl)
  } catch {
    return null
  }
  if (target.protocol !== 'https:' || access.protocol !== 'https:') return null
  if (target.username || target.password || access.username || access.password) return null

  const host = target.hostname.toLowerCase()
  const accessHost = access.hostname.toLowerCase()
  if (host === accessHost) {
    return mainPortMatches(target.port, access.port) ? target.toString() : null
  }

  const rawWildcard = policy.appHostname.trim().toLowerCase()
  if (!rawWildcard.startsWith('*.')) return null
  const base = rawWildcard.slice(2)
  if (!base || host === base || !host.endsWith(`.${base}`)) return null
  if (target.port !== '' && target.port !== '443') return null
  return target.toString()
}

/** Reuse the same connection status and host checks on the desk and disk pages. */
export function readyAppHref(current: WorkspaceConnections | null, kind: ConnectionKind, policy: LinkPolicy | null) {
  const app = current?.items.find(item =>
    item.kind === kind && item.status === 'ready' && item.access_mode === 'direct')
  return safeCoderHref(app?.href, policy)
}

/** 工作区主站链接同样按受控配置校验。 */
export function isSafeWorkspaceUrl(href: string | null | undefined, policy: LinkPolicy | null): boolean {
  return safeCoderHref(href, policy) !== null
}
