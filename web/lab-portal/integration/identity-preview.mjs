#!/usr/bin/env node
// 本机回环身份候选预览：只读 W2 的 handoff.json，静态服务 Portal，并把
// Policy 公开前缀 / 其余官方 Coder 路径分别转发到交接文件里的本次回环后端。
// 不读取 browser-fixtures，不接收请求参数作为代理目标，不注入服务 token。
import { createServer, request as httpRequest } from 'node:http'
import { request as httpsRequest } from 'node:https'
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

function proxy(targetOrigin, req, res) {
  const target = new URL(req.url, targetOrigin)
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

export function startIdentityPreview({ handoff, dist, portOverride }) {
  const distDir = resolve(dist)
  if (!existsSync(join(distDir, 'index.html'))) fail(`dist 不存在：${distDir}`)
  if (!isIdentityBuild(distDir)) fail('dist 不是 identity 构建（缺少“回环身份候选”标记）')
  if (!Number.isInteger(handoff.public_port)) fail('handoff 未经校验，缺少 public_port')
  const port = handoff.public_port
  if (portOverride !== undefined && Number(portOverride) !== port) {
    fail(`--port ${portOverride} 与 handoff.public_origin 端口 ${port} 不一致`)
  }
  if (port === 4190) fail('不能覆盖 4190 评审端口')

  const server = createServer((req, res) => {
    const url = new URL(req.url, `http://${req.headers.host ?? '127.0.0.1'}`)
    const route = classifyRoute(url.pathname)
    // 不记录 query（可能含 OIDC code/state）与任何 Cookie/token。
    res.on('finish', () => console.log(`${req.method} ${url.pathname} ${res.statusCode} ${route}`))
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
    if (route === 'portal') {
      serveStatic(distDir, url.pathname, res)
      return
    }
    proxy(route === 'policy' ? handoff.policy_public_origin : handoff.coder_api_origin, req, res)
  })

  server.on('upgrade', (req, socket, head) => {
    const url = new URL(req.url, `http://${req.headers.host ?? '127.0.0.1'}`)
    const route = classifyRoute(url.pathname)
    if (route !== 'coder') {
      socket.destroy()
      return
    }
    const target = new URL(req.url, handoff.coder_api_origin)
    const upstream = httpRequest({
      hostname: target.hostname,
      port: target.port,
      path: target.pathname + target.search,
      method: req.method,
      headers: { ...req.headers, host: target.host },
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
    if (head?.length) socket.write(head)
  })

  return new Promise((resolveServer, rejectServer) => {
    server.once('error', (error) => {
      if (error.code === 'EADDRINUSE') rejectServer(new Error(`identity-preview: 端口 ${port} 已被占用；不杀占用者`))
      else rejectServer(error)
    })
    server.listen(port, '127.0.0.1', () => {
      resolveServer({ server, port, handoff })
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
  const { server, port } = await startIdentityPreview({ handoff, dist, portOverride })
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
