/**
 * 统一官方 OIDC 登录入口。固定 v2.38.7 的 `/api/v2/users/oidc/callback`
 * 会直接 307 到本次 IdP，不再先显示 Email/GitHub/OpenID Connect 三选一。
 * 门户不收集密码、不签发会话、不解析或交换 code/state。
 */
export function oidcLoginHref(returnTo?: string): string {
  const fallback = '/lab/'
  const target = returnTo ?? (typeof window !== 'undefined' ? `${window.location.pathname}${window.location.search}` : fallback)
  const safeTarget = target.startsWith('/lab/') || target === '/lab' ? target : fallback
  return `/api/v2/users/oidc/callback?redirect=${encodeURIComponent(safeTarget)}`
}

export const coderLoginHref = oidcLoginHref


/** 从同源官方 Coder 页面读取 CSRF meta；CSRF 不是会话 token，用于同源的单次操作。 */
export async function coderCsrfToken(signal?: AbortSignal): Promise<string> {
  const response = await fetch('/', { credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal })
  if (!response.ok) throw new Error(`Coder 页面 HTTP ${response.status}`)
  const html = await response.text()
  const patterns = [
    /<meta[^>]+property=["']csrf-token["'][^>]+content=["']([^"']+)["']/i,
    /<meta[^>]+content=["']([^"']+)["'][^>]+property=["']csrf-token["']/i,
  ]
  for (const pattern of patterns) {
    const match = pattern.exec(html)
    if (match?.[1]) return match[1]
  }
  throw new Error('Coder 页面缺少 CSRF token')
}
