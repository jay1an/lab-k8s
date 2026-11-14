#!/usr/bin/env node
// 本地静态预览：服务指定 dist 于 /lab/，无 API 代理，用于验证正式/评审构建。
//   node integration/serve-dist.mjs <dist-dir> <port>
import http from 'node:http'
import { readFile, stat } from 'node:fs/promises'
import { extname, join, normalize, resolve } from 'node:path'

const dir = resolve(process.argv[2] ?? 'dist')
const port = Number(process.argv[3] ?? 4188)
const unauthorized = process.argv.includes('--unauthorized')
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.map': 'application/json; charset=utf-8',
}

http
  .createServer(async (req, res) => {
    const url = new URL(req.url, `http://127.0.0.1:${port}`)
    let pathname = url.pathname
    if (unauthorized && pathname.startsWith('/api/v2/lab/platform/')) {
      res.writeHead(401, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ code: 'UNAUTHENTICATED', message: 'evidence: no session', request_id: 'r6-login-handoff' }))
      return
    }
    if (pathname === '/lab') {
      res.writeHead(308, { Location: '/lab/' })
      res.end()
      return
    }
    if (!pathname.startsWith('/lab/')) {
      res.writeHead(404)
      res.end('not found')
      return
    }
    pathname = pathname.slice('/lab'.length)
    const target = normalize(join(dir, pathname))
    if (!target.startsWith(dir)) {
      res.writeHead(403)
      res.end('forbidden')
      return
    }
    let file = target
    try {
      const info = await stat(file)
      if (info.isDirectory()) file = join(target, 'index.html')
    } catch {
      file = join(dir, 'index.html')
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
  })
  .listen(port, '127.0.0.1', () => console.log(`static preview http://127.0.0.1:${port}/lab/ (${dir})`))
