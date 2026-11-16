/**
 * 门户退出所需的非敏感公开配置。优先读取本机预览从已校验 handoff 生成的
 * `/lab/identity-config.json`；正式静态候选可用 VITE_IDP_* 公开构建配置。
 * 不包含 client secret、access/refresh/id token。
 */
export interface IdentityRuntimeConfig {
  schema_version: 'lab.identity-runtime.v1'
  issuer: string
  client_id: string
  end_session_endpoint: string
  post_logout_redirect_uri: string
}

export class LogoutError extends Error {
  stage: 'coder' | 'config' | 'idp'
  constructor(stage: 'coder' | 'config' | 'idp', message: string) {
    super(message)
    this.name = 'LogoutError'
    this.stage = stage
  }
}

function validLoopbackUrl(raw: string): URL {
  let url: URL
  try {
    url = new URL(raw)
  } catch {
    throw new Error('URL 非法')
  }
  if (!['http:', 'https:'].includes(url.protocol)) throw new Error('URL 协议非法')
  if (url.username || url.password || url.search || url.hash) throw new Error('URL 不能含凭据/query/fragment')
  if (url.protocol === 'http:' && !['127.0.0.1', 'localhost'].includes(url.hostname)) {
    throw new Error('本机候选只接受回环主机')
  }
  return url
}

export function validateIdentityConfig(raw: unknown): IdentityRuntimeConfig {
  if (!raw || typeof raw !== 'object') throw new Error('配置不是对象')
  const value = raw as Record<string, unknown>
  if (value.schema_version !== 'lab.identity-runtime.v1') throw new Error('配置版本不支持')
  if (typeof value.issuer !== 'string' || typeof value.client_id !== 'string') throw new Error('issuer/client_id 缺失')
  if (!/^[A-Za-z0-9._-]{1,128}$/.test(value.client_id)) throw new Error('client_id 非法')
  if (typeof value.end_session_endpoint !== 'string' || typeof value.post_logout_redirect_uri !== 'string') {
    throw new Error('退出端点/回跳缺失')
  }
  const issuer = validLoopbackUrl(value.issuer)
  if (!/^\/realms\/[A-Za-z0-9._-]+$/.test(issuer.pathname)) throw new Error('issuer 路径非法')
  const end = validLoopbackUrl(value.end_session_endpoint)
  if (end.origin !== issuer.origin || end.pathname !== `${issuer.pathname}/protocol/openid-connect/logout`) {
    throw new Error('退出端点必须属于本次 issuer 的官方 end-session 路径')
  }
  const post = validLoopbackUrl(value.post_logout_redirect_uri)
  const current = typeof window !== 'undefined' ? window.location.origin : ''
  if (post.origin !== current || post.pathname !== '/lab/signed-out') throw new Error('退出回跳必须是当前 origin 的 /lab/signed-out')
  return {
    schema_version: 'lab.identity-runtime.v1',
    issuer: issuer.origin + issuer.pathname,
    client_id: value.client_id,
    end_session_endpoint: end.origin + end.pathname,
    post_logout_redirect_uri: post.origin + post.pathname,
  }
}

export async function loadIdentityRuntimeConfig(): Promise<IdentityRuntimeConfig> {
  try {
    const response = await fetch('/lab/identity-config.json', { credentials: 'same-origin', cache: 'no-store' })
    if (response.ok) return validateIdentityConfig(await response.json())
  } catch {
    // 正式静态构建可能没有运行时端点，下面回退公开构建配置。
  }
  const env = import.meta.env
  if (env.VITE_IDP_ISSUER && env.VITE_IDP_CLIENT_ID && env.VITE_IDP_END_SESSION_ENDPOINT && env.VITE_IDP_POST_LOGOUT_REDIRECT) {
    return validateIdentityConfig({
      schema_version: 'lab.identity-runtime.v1',
      issuer: env.VITE_IDP_ISSUER,
      client_id: env.VITE_IDP_CLIENT_ID,
      end_session_endpoint: env.VITE_IDP_END_SESSION_ENDPOINT,
      post_logout_redirect_uri: env.VITE_IDP_POST_LOGOUT_REDIRECT,
    })
  }
  throw new LogoutError('config', '身份服务退出参数未配置')
}

export function endSessionHref(config: IdentityRuntimeConfig): string {
  const url = new URL(config.end_session_endpoint)
  url.searchParams.set('client_id', config.client_id)
  url.searchParams.set('post_logout_redirect_uri', config.post_logout_redirect_uri)
  return url.toString()
}
