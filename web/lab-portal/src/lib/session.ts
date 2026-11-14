/**
 * 官方 Coder 登录交接。固定版本的前端使用 `/login?redirect=` 返回原页面
 * （见 target/review-round1/coder/site/src/utils/redirect.ts）。
 * 门户不收集密码、不签发会话、不在 URL 里携带 token。
 */
export function coderLoginHref(returnTo?: string): string {
  const fallback = '/lab/'
  const target = returnTo ?? (typeof window !== 'undefined' ? `${window.location.pathname}${window.location.search}` : fallback)
  const safeTarget = target.startsWith('/lab/') || target === '/lab' ? target : fallback
  return `/login?redirect=${encodeURIComponent(safeTarget)}`
}
