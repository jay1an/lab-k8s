#!/usr/bin/env node
// Same-origin development gateway for the Lab Portal. It serves the built SPA
// at /lab/ and proxies /api/v2/lab/platform to a loopback Lab API, which is what
// the real site gateway must do. It is loopback-only test tooling.
//
//   node portal-proxy.mjs [--port 4180] [--dist ../dist] [--api http://127.0.0.1:18099]
//
// Session selection for demos: open /lab/?token=member or /lab/?token=admin.
// The proxy sets the official Coder cookie and redirects.
import http from 'node:http'
import { readFile, stat } from 'node:fs/promises'
import { extname, join, normalize, resolve } from 'node:path'

const args = new Map()
for (let i = 2; i < process.argv.length; i += 2) args.set(process.argv[i], process.argv[i + 1])

const port = Number(args.get('--port') ?? process.env.PORTAL_PORT ?? 4180)
const dist = resolve(args.get('--dist') ?? process.env.PORTAL_DIST ?? 'dist')
const apiBase = (args.get('--api') ?? process.env.LAB_API_URL ?? 'http://127.0.0.1:18099').replace(/\/$/, '')
const tokens = {
  trainer: process.env.TRAINER_SESSION_TOKEN,
  member: process.env.MEMBER_SESSION_TOKEN ?? 'member-session-token-w4r4',
  admin: process.env.ADMIN_SESSION_TOKEN ?? 'admin-session-token-w4r4',
  advanced: process.env.ADVANCED_SESSION_TOKEN ?? 'advanced-session-token-w4r4',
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

async function serveStatic(pathname, res) {
  const relative = pathname.replace(/^\/lab\/?/, '')
  const target = normalize(join(dist, relative))
  if (!target.startsWith(dist)) {
    res.writeHead(403)
    res.end('forbidden')
    return
  }
  let file = target
  try {
    const info = await stat(file)
    if (info.isDirectory()) file = join(target, 'index.html')
  } catch {
    file = join(dist, 'index.html') // SPA fallback
  }
  try {
    const body = await readFile(file)
    res.writeHead(200, {
      'Content-Type': MIME[extname(file)] ?? 'application/octet-stream',
      'Cache-Control': file.endsWith('index.html') ? 'no-cache' : 'public, max-age=31536000, immutable',
    })
    res.end(body)
  } catch {
    res.writeHead(404)
    res.end('not found')
  }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${port}`)

  if (url.pathname.startsWith('/api/v2/lab/platform/')) {
    const upstream = new URL(apiBase + url.pathname + url.search)
    const headers = {}
    for (const name of ['content-type', 'cookie', 'origin', 'x-lab-csrf', 'idempotency-key', 'accept']) {
      const value = req.headers[name]
      if (value) headers[name] = value
    }
    const chunks = []
    for await (const chunk of req) chunks.push(chunk)
    const body = chunks.length ? Buffer.concat(chunks) : undefined
    try {
      const response = await fetch(upstream, { method: req.method, headers, body })
      const buffer = Buffer.from(await response.arrayBuffer())
      const outHeaders = {}
      for (const [key, value] of response.headers.entries()) {
        if (key === 'set-cookie' || key === 'content-length' || key === 'transfer-encoding') continue
        outHeaders[key] = value
      }
      res.writeHead(response.status, outHeaders)
      res.end(buffer)
    } catch (error) {
      res.writeHead(502, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ code: 'UNAVAILABLE', message: `Lab API unreachable: ${error.message}`, request_id: 'dev-proxy' }))
    }
    return
  }

  const token = url.searchParams.get('token')
  if (token && Object.hasOwn(tokens, token) && tokens[token]) {
    url.searchParams.delete('token')
    url.searchParams.set('mode', 'live')
    res.writeHead(302, {
      'Set-Cookie': `coder_session_token=${tokens[token]}; Path=/; HttpOnly; SameSite=Lax`,
      Location: `${url.pathname}${url.search}`,
    })
    res.end()
    return
  }

  if (url.pathname === '/healthz') {
    res.writeHead(200)
    res.end('ok')
    return
  }

  await serveStatic(url.pathname, res)
})

server.listen(port, '127.0.0.1', () => {
  console.log(`portal proxy http://127.0.0.1:${port}/lab/  (api -> ${apiBase}, dist -> ${dist})`)
})
