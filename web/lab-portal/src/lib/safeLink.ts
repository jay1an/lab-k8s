import type { LinkPolicy } from './linkPolicy'

/**
 * 只允许打开受控配置内的 https 链接：
 * - 主机必须是配置的公开主站，或 app wildcard 下的子域；
 * - 端口必须是 443 或配置主站显式使用的端口；
 * - 拒绝凭据、非 https、javascript/data/file 等协议。
 * 任何不确定的目标都返回 null（fail closed）。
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

  const allowedPorts = new Set(['', '443'])
  if (access.port) allowedPorts.add(access.port)
  if (!allowedPorts.has(target.port)) return null

  const host = target.hostname.toLowerCase()
  const accessHost = access.hostname.toLowerCase()
  if (host === accessHost) return target.toString()

  const wildcard = policy.appHostname.trim().toLowerCase().replace(/^\*\./, '')
  if (!wildcard) return null
  if (host === wildcard || host.endsWith(`.${wildcard}`)) return target.toString()
  return null
}

/** 工作区主站链接同样按受控配置校验。 */
export function isSafeWorkspaceUrl(href: string | null | undefined, policy: LinkPolicy | null): boolean {
  return safeCoderHref(href, policy) !== null
}
