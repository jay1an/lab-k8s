/**
 * 门户退出所需的非敏感公开配置。优先读取本机预览从已校验 handoff 生成的
 * `/lab/identity-config.json`；正式静态候选只在明确声明且提供可信 issuer
 * 锚点时加载 VITE_IDP_*，不把打包机上的任意值当可信来源。
 * 不包含 client secret、access/refresh/id token。
 */
export interface IdentityRuntimeConfig {
  schema_version: 'lab.identity-runtime.v1'
  issuer: string
  client_id: string
  end_session_endpoint: string
  post_logout_redirect_uri: string
}

export type LogoutStage = 'coder' | 'config' | 'idp'

export class LogoutError extends Error {
  stage: LogoutStage
  constructor(stage: LogoutStage, message: string) {
    super(message)
    this.name = 'LogoutError'
    this.stage = stage
  }
}

function isLoopbackHost(hostname: string): boolean {
  return hostname === '127.0.0.1' || hostname === 'localhost'
}

function rawUserinfo(raw: string): boolean {
  return /^https?:\/\/[^/?#]*@/i.test(raw)
}

function parseUrl(raw: unknown): URL {
  if (typeof raw !== 'string' || rawUserinfo(raw)) throw new Error('URL 含 userinfo 或非字符串')
  let url: URL
  try {
    url = new URL(raw)
  } catch {
    throw new Error('URL 非法')
  }
  if (!['http:', 'https:'].includes(url.protocol)) throw new Error('URL 协议非法')
  if (url.username || url.password || url.search || url.hash) throw new Error('URL 不能含凭据/query/fragment')
  return url
}

function trustedIssuerOrDefault(raw: unknown, trustedIssuer?: string): URL {
  const issuer = parseUrl(raw)
  if (!/^\/realms\/[A-Za-z0-9._-]+$/.test(issuer.pathname)) throw new Error('issuer 路径非法')
  if (trustedIssuer) {
    const trusted = parseUrl(trustedIssuer)
    if (issuer.origin !== trusted.origin || issuer.pathname !== trusted.pathname) {
      throw new Error('issuer 与可信配置锚点不一致')
    }
    return issuer
  }
  // 无锚点时只接受本机 HTTP 身份候选；未知 HTTPS issuer 一律拒绝，避免“两个 URL 彼此相等”自证。
  if (issuer.protocol !== 'http:' || !isLoopbackHost(issuer.hostname)) {
    throw new Error('缺少可信 issuer 锚点，拒绝未知 HTTPS/外部 issuer')
  }
  return issuer
}

export function validateIdentityConfig(
  raw: unknown,
  { trustedIssuer }: { trustedIssuer?: string } = {},
): IdentityRuntimeConfig {
  if (!raw || typeof raw !== 'object') throw new Error('配置不是对象')
  const value = raw as Record<string, unknown>
  if (value.schema_version !== 'lab.identity-runtime.v1') throw new Error('配置版本不支持')
  if (typeof value.client_id !== 'string' || !/^[A-Za-z0-9._-]{1,128}$/.test(value.client_id)) {
    throw new Error('client_id 非法')
  }
  const issuer = trustedIssuerOrDefault(value.issuer, trustedIssuer)
  const end = parseUrl(value.end_session_endpoint)
  if (end.origin !== issuer.origin || end.pathname !== `${issuer.pathname}/protocol/openid-connect/logout`) {
    throw new Error('退出端点必须属于本次 issuer 的官方 end-session 路径')
  }
  const post = parseUrl(value.post_logout_redirect_uri)
  const current = typeof window !== 'undefined' ? window.location.origin : ''
  if (post.origin !== current || post.pathname !== '/lab/signed-out') {
    throw new Error('退出回跳必须是当前 origin 的 /lab/signed-out')
  }
  return {
    schema_version: 'lab.identity-runtime.v1',
    issuer: issuer.origin + issuer.pathname,
    client_id: value.client_id,
    end_session_endpoint: end.origin + end.pathname,
    post_logout_redirect_uri: post.origin + post.pathname,
  }
}

function staticConfig(): IdentityRuntimeConfig | null {
  const env = import.meta.env
  if (env.VITE_IDP_STATIC_CONFIG !== 'true') return null
  if (!env.VITE_IDP_ISSUER || !env.VITE_IDP_CLIENT_ID || !env.VITE_IDP_END_SESSION_ENDPOINT || !env.VITE_IDP_POST_LOGOUT_REDIRECT) return null
  if (!env.VITE_IDP_TRUSTED_ISSUER) throw new LogoutError('config', '静态退出配置缺少可信 issuer 锚点')
  return validateIdentityConfig(
    {
      schema_version: 'lab.identity-runtime.v1',
      issuer: env.VITE_IDP_ISSUER,
      client_id: env.VITE_IDP_CLIENT_ID,
      end_session_endpoint: env.VITE_IDP_END_SESSION_ENDPOINT,
      post_logout_redirect_uri: env.VITE_IDP_POST_LOGOUT_REDIRECT,
    },
    { trustedIssuer: env.VITE_IDP_TRUSTED_ISSUER },
  )
}

export async function loadIdentityRuntimeConfig(signal?: AbortSignal): Promise<IdentityRuntimeConfig> {
  let response: Response
  try {
    response = await fetch('/lab/identity-config.json', { credentials: 'same-origin', cache: 'no-store', signal })
  } catch {
    throw new LogoutError('config', '无法读取身份服务退出配置')
  }
  if (response.status === 404) {
    const fallback = staticConfig()
    if (fallback) return fallback
    throw new LogoutError('config', '身份服务退出配置不存在')
  }
  if (!response.ok) throw new LogoutError('config', `身份服务退出配置 HTTP ${response.status}`)
  let data: unknown
  try {
    data = await response.json()
  } catch {
    throw new LogoutError('config', '身份服务退出配置不是合法 JSON')
  }
  try {
    return validateIdentityConfig(data, { trustedIssuer: import.meta.env.VITE_IDP_TRUSTED_ISSUER })
  } catch (reason) {
    throw new LogoutError('config', reason instanceof Error ? reason.message : '身份服务退出配置非法')
  }
}

export function endSessionHref(config: IdentityRuntimeConfig, state?: string): string {
  const url = new URL(config.end_session_endpoint)
  url.searchParams.set('client_id', config.client_id)
  url.searchParams.set('post_logout_redirect_uri', config.post_logout_redirect_uri)
  if (state) url.searchParams.set('state', state)
  return url.toString()
}
