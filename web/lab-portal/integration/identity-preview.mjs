#!/usr/bin/env node
// 本机回环身份候选预览：只读 W2 的 handoff.json，静态服务 Portal，并把
// Policy 公开前缀 / 其余官方 Coder 路径分别转发到交接文件里的本次回环后端。
// 不读取 browser-fixtures，不接收请求参数作为代理目标，不注入服务 token。
import { createServer, request as httpRequest } from 'node:http'
import { request as httpsRequest } from 'node:https'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, extname, join, normalize, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const SCHEMA_VERSION = 'lab.identity-candidate.v1'
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost'])
const HOP_HEADERS = new Set([
  'connection',
  'keep-alive',
  'proxy-authenticate',
  'proxy-authorization',
  'te',
  'trailer',
  'transfer-encoding',
  'upgrade',
])

function fail(message) {
  throw new Error(`identity-preview: ${message}`)
}

export function parseLoopbackOrigin(value, { allowPath = false, label = 'origin' } = {}) {
  if (typeof value !== 'string' || value.length === 0) fail(`${label} 缺失`)
  let url
  try {
    url = new URL(value)
  } catch {
    fail(`${label} 不是合法 URL`)
  }
  if (url.protocol !== 'http:') fail(`${label} 必须是本机 http，不接受 ${url.protocol}`)
  // WHATWG 会把 http://@host 规范化为无用户名，必须直接检查原始 authority。
  if (/^http:\/\/[^/?#]*@/i.test(value)) fail(`${label} 不能含 userinfo`)
  if (url.username || url.password) fail(`${label} 不能含 userinfo`)
  if (url.search || url.hash) fail(`${label} 不能含 query/fragment`)
  if (!LOOPBACK_HOSTS.has(url.hostname)) fail(`${label} 必须是回环主机（127.0.0.1/localhost）`)
  if (!url.port) fail(`${label} 必须带显式端口`)
  const port = Number(url.port)
  if (!Number.isInteger(port) || port < 1024 || port > 65535) fail(`${label} 端口必须是 1024-65535`)
  if (!allowPath && url.pathname !== '/' && url.pathname !== '') fail(`${label} 不能含路径`)
  if (allowPath && !/^\/realms\/[A-Za-z0-9._-]+$/.test(url.pathname)) fail(`${label} 必须是 /realms/<realm>`)
  return url
}

export function validateHandoff(raw, now = Date.now()) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) fail('handoff 必须是 JSON 对象')
  if (raw.schema_version !== SCHEMA_VERSION) fail(`schema_version 必须是 ${SCHEMA_VERSION}`)
  if (typeof raw.candidate_id !== 'string' || !/^[A-Za-z0-9_-]{8,64}$/.test(raw.candidate_id)) fail('candidate_id 非法')
  if (typeof raw.source_ref !== 'string' || !/^[0-9a-f]{7,64}$/.test(raw.source_ref)) fail('source_ref 非法')
  if (raw.state !== 'backends_ready') fail(`state 必须是 backends_ready，实际 ${String(raw.state)}`)
  if (raw.synthetic !== true) fail('synthetic 必须是 true')
  const expires = Date.parse(raw.expires_at)
  if (!Number.isFinite(expires)) fail('expires_at 不是 RFC3339 时间')
  if (expires <= now) fail('handoff 已过期')
  if (expires > now + 24 * 60 * 60 * 1000) fail('handoff 有效期超过 24 小时')

  const publicOrigin = parseLoopbackOrigin(raw.public_origin, { label: 'public_origin' })
  const coder = parseLoopbackOrigin(raw.coder_api_origin, { label: 'coder_api_origin' })
  const policy = parseLoopbackOrigin(raw.policy_public_origin, { label: 'policy_public_origin' })
  const idp = parseLoopbackOrigin(raw.idp_issuer, { allowPath: true, label: 'idp_issuer' })
  const ports = [publicOrigin.port, coder.port, policy.port, idp.port]
  if (new Set(ports).size !== ports.length) fail('public/Coder/Policy/IdP 必须使用不同端口')

  const logoutFields = ['idp_client_id', 'idp_end_session_endpoint', 'post_logout_redirect_uri']
  const present = logoutFields.filter((key) => raw[key] !== undefined)
  let logout = null
  if (present.length > 0) {
    if (present.length !== logoutFields.length) fail('退出配置字段必须同时提供')
    if (typeof raw.idp_client_id !== 'string' || !/^[A-Za-z0-9._-]{1,128}$/.test(raw.idp_client_id)) fail('idp_client_id 非法')
    let end
    let post
    try {
      end = new URL(raw.idp_end_session_endpoint)
      post = new URL(raw.post_logout_redirect_uri)
    } catch {
      fail('退出端点/回跳不是合法 URL')
    }
    for (const [label, url] of [['end_session', end], ['post_logout', post]]) {
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
        fail(`${label} 必须是干净 URL`)
      }
      if (!LOOPBACK_HOSTS.has(url.hostname)) fail(`${label} 必须是回环主机`)
    }
    if (end.origin !== idp.origin || end.pathname !== `${idp.pathname}/protocol/openid-connect/logout`) {
      fail('end_session 必须属于本次 issuer 的官方路径')
    }
    if (post.origin !== publicOrigin.origin || post.pathname !== '/lab/signed-out') {
      fail('post_logout_redirect_uri 必须是本次 public_origin 的 /lab/signed-out')
    }
    logout = {
      idp_client_id: raw.idp_client_id,
      idp_end_session_endpoint: end.origin + end.pathname,
      post_logout_redirect_uri: post.origin + post.pathname,
    }
  }

  return {
    schema_version: raw.schema_version,
    candidate_id: raw.candidate_id,
    source_ref: raw.source_ref,
    state: raw.state,
    synthetic: raw.synthetic,
    expires_at: raw.expires_at,
    public_origin: publicOrigin.origin,
    public_port: Number(publicOrigin.port),
    coder_api_origin: coder.origin,
    policy_public_origin: policy.origin,
    idp_issuer: idp.toString().replace(/\/$/, ''),
    ...(logout ?? {}),
  }
}

export function readHandoffFile(path, now = Date.now()) {
  if (!path || !path.startsWith('/')) fail('--handoff 必须是绝对路径')
  const file = resolve(path)
  if (!existsSync(file)) fail(`handoff 不存在：${file}`)
  const info = statSync(file)
  if (!info.isFile()) fail('handoff 不是普通文件')
  if ((info.mode & 0o777) !== 0o600) fail(`handoff 权限必须是 0600，实际 ${(info.mode & 0o777).toString(8)}`)
  const dirInfo = statSync(dirname(file))
  if ((dirInfo.mode & 0o777) !== 0o700) fail(`handoff 目录权限必须是 0700，实际 ${(dirInfo.mode & 0o777).toString(8)}`)
  let parsed
  try {
    parsed = JSON.parse(readFileSync(file, 'utf8'))
  } catch {
    fail('handoff 不是合法 JSON')
  }
  return validateHandoff(parsed, now)
}

/** 路径分类：只按固定前缀，不读取请求参数/任意 Host。 */
export function classifyRoute(pathname) {
  if (pathname === '/healthz') return 'preview-health'
  if (pathname === '/internal' || pathname.startsWith('/internal/')) return 'deny'
  if (pathname === '/lab' || pathname.startsWith('/lab/')) return 'portal'
  if (pathname === '/api/v2/lab/platform' || pathname.startsWith('/api/v2/lab/platform/')) return 'policy'
  return 'coder'
}

export function identityRuntimeConfig(handoff) {
  if (!handoff.idp_client_id || !handoff.idp_end_session_endpoint || !handoff.post_logout_redirect_uri) return null
  return {
    schema_version: 'lab.identity-runtime.v1',
    issuer: handoff.idp_issuer,
    client_id: handoff.idp_client_id,
    end_session_endpoint: handoff.idp_end_session_endpoint,
    post_logout_redirect_uri: handoff.post_logout_redirect_uri,
  }
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.map': 'application/json; charset=utf-8',
  '.woff2': 'font/woff2',
}

function isIdentityBuild(dist) {
  const assets = join(dist, 'assets')
  if (!existsSync(assets)) return false
  for (const name of readdirSync(assets)) {
    if (!name.endsWith('.js')) continue
    if (readFileSync(join(assets, name), 'utf8').includes('回环身份候选')) return true
  }
  return false
}

function serveStatic(dist, pathname, res) {
  if (pathname === '/lab') {
    res.writeHead(308, { Location: '/lab/' })
    res.end()
    return
  }
  let rel = pathname.slice('/lab'.length)
  if (rel === '' || rel.endsWith('/')) rel += 'index.html'
  const target = normalize(join(dist, rel))
  if (!target.startsWith(dist)) {
    res.writeHead(403)
    res.end('forbidden')
    return
  }
  let file = target
  if (!existsSync(file) || statSync(file).isDirectory()) {
    if (extname(pathname)) {
      res.writeHead(404)
      res.end('not found')
      return
    }
    file = join(dist, 'index.html')
  }
  try {
    const body = readFileSync(file)
    res.writeHead(200, {
      'Content-Type': MIME[extname(file)] ?? 'application/octet-stream',
      'Cache-Control': file.endsWith('index.html') ? 'no-store' : 'public, max-age=31536000, immutable',
      'X-Content-Type-Options': 'nosniff',
    })
    res.end(body)
  } catch {
    res.writeHead(404)
    res.end('not found')
  }
}

function badRequest(res, message) {
  res.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
  res.end(message)
}

/**
 * 只接受 origin-form path?query。拒绝 absolute-form、//authority、反斜杠、
 * 控制字符和任何会让 WHATWG 解析出别的 origin 的输入；代理只使用返回值。
 */
export function parseRequestTarget(raw) {
  if (typeof raw !== 'string' || !raw.startsWith('/')) return null
  if (raw.startsWith('//')) return null
  if (raw.includes('\\') || raw.includes('#')) return null
  if (/[\u0000-\u001f\u007f]/.test(raw)) return null
  let url
  try {
    url = new URL(raw, 'http://preview.invalid')
  } catch {
    return null
  }
  if (url.origin !== 'http://preview.invalid') return null
  if (url.pathname === '' || !url.pathname.startsWith('/') || url.pathname.startsWith('//')) return null
  return { pathname: url.pathname, search: url.search }
}

function proxy(targetOrigin, requestTarget, req, res) {
  const target = new URL(requestTarget.pathname + requestTarget.search, targetOrigin)
  const base = new URL(targetOrigin)
  if (target.origin !== base.origin) {
    badRequest(res, 'bad target')
    return
  }
  const isHttps = target.protocol === 'https:'
  const doRequest = isHttps ? httpsRequest : httpRequest
  const headers = {}
  for (const [key, value] of Object.entries(req.headers)) {
    if (!HOP_HEADERS.has(key.toLowerCase())) headers[key] = value
  }
  headers.host = target.host
  const upstream = doRequest(
    {
      protocol: target.protocol,
      hostname: target.hostname,
      port: target.port,
      method: req.method,
      path: target.pathname + target.search,
      headers,
      timeout: 20000,
    },
    (upstreamRes) => {
      const responseHeaders = {}
      for (const [key, value] of Object.entries(upstreamRes.headers)) {
        if (!HOP_HEADERS.has(key.toLowerCase())) responseHeaders[key] = value
      }
      res.writeHead(upstreamRes.statusCode ?? 502, responseHeaders)
      upstreamRes.pipe(res)
    },
  )
  upstream.on('timeout', () => upstream.destroy(new Error('timeout')))
  upstream.on('error', () => {
    if (!res.headersSent) {
      res.writeHead(502, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
      res.end('身份候选后端不可用')
    } else {
      res.destroy()
    }
  })
  req.pipe(upstream)
}

function fileHash(path) {
  try {
    return createHash('sha256').update(readFileSync(path)).digest('hex')
  } catch {
    return null
  }
}

export function startIdentityPreview({ handoff, dist, portOverride, handoffPath, onRetire }) {
  const distDir = resolve(dist)
  if (!existsSync(join(distDir, 'index.html'))) fail(`dist 不存在：${distDir}`)
  if (!isIdentityBuild(distDir)) fail('dist 不是 identity 构建（缺少“回环身份候选”标记）')
  if (!Number.isInteger(handoff.public_port)) fail('handoff 未经校验，缺少 public_port')
  const port = handoff.public_port
  if (portOverride !== undefined && Number(portOverride) !== port) {
    fail(`--port ${portOverride} 与 handoff.public_origin 端口 ${port} 不一致`)
  }
  if (port === 4190) fail('不能覆盖 4190 评审端口')

  const expiresAt = Date.parse(handoff.expires_at)
  const initialHash = handoffPath ? fileHash(handoffPath) : null
  if (handoffPath && !initialHash) fail('无法读取 handoff')
  let retired = false
  let expiryTimer = null
  let pollTimer = null

  const server = createServer((req, res) => {
    try {
      if (retired) {
        res.writeHead(503, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
        res.end('身份候选已停止')
        return
      }
      const requestTarget = parseRequestTarget(req.url)
      if (!requestTarget) {
        badRequest(res, 'bad request target')
        return
      }
      const route = classifyRoute(requestTarget.pathname)
      // 不记录 query（可能含 OIDC code/state）与任何 Cookie/token。
      res.on('finish', () => console.log(`${req.method} ${requestTarget.pathname} ${res.statusCode} ${route}`))
      if (route === 'preview-health') {
        res.writeHead(200, { 'Content-Type': 'text/plain', 'Cache-Control': 'no-store' })
        res.end('ok')
        return
      }
      if (route === 'deny') {
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
        res.end('not found')
        return
      }
      if (requestTarget.pathname === '/lab/identity-config.json') {
        const config = identityRuntimeConfig(handoff)
        if (!config) {
          res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
          res.end(JSON.stringify({ schema_version: 'lab.identity-runtime.v1', error: 'logout_not_configured' }))
          return
        }
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
        res.end(JSON.stringify(config))
        return
      }
      if (route === 'portal') {
        serveStatic(distDir, requestTarget.pathname, res)
        return
      }
      proxy(route === 'policy' ? handoff.policy_public_origin : handoff.coder_api_origin, requestTarget, req, res)
    } catch {
      if (!res.headersSent) badRequest(res, 'bad request')
      else res.destroy()
    }
  })

  server.on('upgrade', (req, socket) => {
    try {
      if (retired) {
        socket.destroy()
        return
      }
      const requestTarget = parseRequestTarget(req.url)
      if (!requestTarget) {
        socket.end('HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n')
        socket.destroy()
        return
      }
      const route = classifyRoute(requestTarget.pathname)
      if (route !== 'coder') {
        socket.end('HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n')
        socket.destroy()
        return
      }
      const target = new URL(requestTarget.pathname + requestTarget.search, handoff.coder_api_origin)
      const base = new URL(handoff.coder_api_origin)
      if (target.origin !== base.origin) {
        socket.destroy()
        return
      }
      const upstream = httpRequest({
        hostname: base.hostname,
        port: base.port,
        path: target.pathname + target.search,
        method: req.method,
        headers: { ...req.headers, host: base.host },
      })
      upstream.on('upgrade', (upstreamRes, upstreamSocket) => {
        socket.write(
          `HTTP/1.1 101 Switching Protocols\r\n${Object.entries(upstreamRes.headers)
            .map(([key, value]) => `${key}: ${value}`)
            .join('\r\n')}\r\n\r\n`,
        )
        upstreamSocket.pipe(socket)
        socket.pipe(upstreamSocket)
      })
      upstream.on('error', () => socket.destroy())
      upstream.end()
    } catch {
      socket.destroy()
    }
  })

  function retire(reason) {
    if (retired) return
    retired = true
    if (expiryTimer) clearTimeout(expiryTimer)
    if (pollTimer) clearInterval(pollTimer)
    server.close()
    server.closeAllConnections?.()
    onRetire?.(reason)
  }

  function armExpiry() {
    const delay = Math.max(0, expiresAt - Date.now())
    expiryTimer = setTimeout(() => retire('handoff 已过期'), Math.min(delay, 2 ** 31 - 1))
    expiryTimer.unref?.()
  }

  function armWatch() {
    if (!handoffPath) return
    pollTimer = setInterval(() => {
      const current = fileHash(handoffPath)
      if (!current) retire('handoff 已删除或不可读')
      else if (current !== initialHash) retire('handoff 已被替换')
      else if (Date.now() >= expiresAt) retire('handoff 已过期')
    }, 1000)
    pollTimer.unref?.()
  }

  return new Promise((resolveServer, rejectServer) => {
    server.once('error', (error) => {
      if (error.code === 'EADDRINUSE') rejectServer(new Error(`identity-preview: 端口 ${port} 已被占用；不杀占用者`))
      else rejectServer(error)
    })
    server.listen(port, '127.0.0.1', () => {
      if (Date.now() >= expiresAt) retire('handoff 已过期')
      else {
        armExpiry()
        armWatch()
      }
      resolveServer({ server, port, handoff, retire })
    })
  })
}

function arg(name, fallback = undefined) {
  const index = process.argv.indexOf(name)
  return index >= 0 ? process.argv[index + 1] : fallback
}

async function main() {
  const handoffPath = arg('--handoff', process.env.LAB_IDENTITY_HANDOFF)
  if (!handoffPath) {
    console.error('usage: node integration/identity-preview.mjs --handoff /abs/handoff.json [--dist dist] [--port <same>]')
    process.exit(2)
  }
  const handoff = readHandoffFile(handoffPath)
  const dist = arg('--dist', join(dirname(fileURLToPath(import.meta.url)), '../dist'))
  const portOverride = arg('--port')
  const { server, port } = await startIdentityPreview({
    handoff,
    dist,
    portOverride,
    handoffPath,
    onRetire: (reason) => {
      console.log(`identity-preview: 已停止（${reason}）`)
      process.exit(0)
    },
  })
  console.log(`identity-preview: candidate=${handoff.candidate_id} source=${handoff.source_ref} url=${handoff.public_origin}/lab/`)
  console.log('identity-preview: 回环身份候选；资源/存储/连接尚未接入；Ctrl+C 停止')
  const stop = () => server.close(() => process.exit(0))
  process.on('SIGINT', stop)
  process.on('SIGTERM', stop)
}

if (process.argv[1] && resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url))) {
  main().catch((error) => {
    console.error(error.message)
    process.exit(1)
  })
}
