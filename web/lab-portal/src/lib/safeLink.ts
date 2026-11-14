/**
 * 只允许打开官方 Coder 及其工作区应用子域下的 HTTPS 链接。
 * 任何未知协议、凭据、非标准端口或外部域都按不可用处理（fail closed），
 * 不把后端返回的任意 href 直接放进页面。
 */
export function safeCoderHref(href: string | null | undefined, coderUrl: string | null | undefined): string | null {
  if (!href || !coderUrl) return null
  let target: URL
  let base: URL
  try {
    target = new URL(href)
    base = new URL(coderUrl)
  } catch {
    return null
  }
  if (target.protocol !== 'https:' || base.protocol !== 'https:') return null
  if (target.username || target.password || base.username || base.password) return null
  if (target.port && target.port !== '443') return null

  const host = target.hostname.toLowerCase()
  const baseHost = base.hostname.toLowerCase()
  if (host === baseHost) return target.toString()

  // 模型：coder.example.com -> *.apps.example.com；只接受受控的应用子域。
  const dot = baseHost.indexOf('.')
  if (dot === -1) return null
  const appSuffix = `.apps.${baseHost.slice(dot + 1)}`
  if (host.endsWith(appSuffix)) return target.toString()
  return null
}

export function isExternalSafeHref(href: string | null | undefined): boolean {
  if (!href) return false
  try {
    const url = new URL(href)
    return url.protocol === 'https:' && !url.username && !url.password
  } catch {
    return false
  }
}
