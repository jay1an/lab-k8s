#!/usr/bin/env node
// 真实预览的 raw HTTP / WebSocket upgrade 反转义 + handoff 运行期退役回归。
// 只使用本次随机回环端口和合成 Cookie；不访问外部、不读 fixtures。
import { createServer as httpServer } from 'node:http'
import { createServer, connect } from 'node:net'
import { chmodSync, mkdirSync, mkdtempSync, rmSync, unlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { startIdentityPreview, validateHandoff } from './identity-preview.mjs'

const dist = resolve(process.env.IDENTITY_DIST ?? join(fileURLToPath(new URL('.', import.meta.url)), '../dist'))
let failed = 0
const pass = (name, condition, detail = '') => {
  console.log(`${condition ? 'PASS' : 'FAIL'}  ${name}${detail ? ' — ' + detail : ''}`)
  if (!condition) failed += 1
}

function freePort() {
  return new Promise((ok) => {
    const server = createServer()
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port
      server.close(() => ok(port))
    })
  })
}
function listener(hits) {
  return new Promise((ok) => {
    const server = httpServer((req, res) => {
      hits?.push({ path: req.url, cookie: req.headers.cookie })
      res.end('upstream')
    })
    server.listen(0, '127.0.0.1', () => ok({ server, port: server.address().port }))
  })
}
function raw(port, payload) {
  return new Promise((ok) => {
    const socket = connect({ host: '127.0.0.1', port }, () => socket.write(payload))
    let data = ''
    socket.on('data', (chunk) => { data += chunk.toString('latin1') })
    socket.on('end', () => ok(data))
    socket.on('error', () => ok(data))
    socket.setTimeout(3000, () => { socket.destroy(); ok(data) })
  })
}
const http = (port, path) => new Promise((ok) => {
  const socket = connect({ host: '127.0.0.1', port }, () => {
    socket.write(`GET ${path} HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nConnection: close\r\n\r\n`)
  })
  let data = ''
  socket.on('data', (chunk) => { data += chunk.toString('latin1') })
  socket.on('end', () => ok(data.split('\r\n')[0]))
  socket.on('error', () => ok(''))
  socket.setTimeout(3000, () => { socket.destroy(); ok('') })
})

const temp = mkdtempSync(join(tmpdir(), 'lab-identity-raw-'))
const servers = []
try {
  const hits = []
  const trap = await listener(hits)
  const coder = await listener()
  const policy = await listener()
  const trapPort = trap.port
  const buildHandoff = (publicPort, overrides = {}) => ({
    schema_version: 'lab.identity-candidate.v1',
    candidate_id: 'raw-check-0001',
    source_ref: '754d2047afa9e44c0cdc59d7b1ec21adaa9c9069',
    state: 'backends_ready',
    synthetic: true,
    expires_at: new Date(Date.now() + 3600_000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
    public_origin: `http://127.0.0.1:${publicPort}`,
    coder_api_origin: `http://127.0.0.1:${coder.port}`,
    policy_public_origin: `http://127.0.0.1:${policy.port}`,
    idp_issuer: `http://127.0.0.1:${awaitPort}/realms/raw-check`,
    ...overrides,
  })
  let awaitPort = await freePort()
  const publicPort = await freePort()
  const dir = join(temp, 'candidate')
  mkdirSync(dir, { mode: 0o700 })
  chmodSync(dir, 0o700)
  const handoffPath = join(dir, 'handoff.json')
  const rawHandoff = buildHandoff(publicPort)
  writeFileSync(handoffPath, JSON.stringify(rawHandoff), { mode: 0o600 })
  chmodSync(handoffPath, 0o600)
  const parsed = validateHandoff(rawHandoff)
  const preview = await startIdentityPreview({ handoff: parsed, dist, handoffPath })
  servers.push(preview.server, trap.server, coder.server, policy.server)

  const before = hits.length
  const absolute = await raw(publicPort, `GET http://127.0.0.1:${trapPort}/absolute HTTP/1.1\r\nHost: 127.0.0.1:${publicPort}\r\nCookie: candidate-probe=synthetic\r\nConnection: close\r\n\r\n`)
  pass('absolute-form 返回 4xx', /^HTTP\/1\.1 400/.test(absolute), absolute.split('\r\n')[0])
  const relative = await raw(publicPort, `GET //127.0.0.1:${trapPort}/relative HTTP/1.1\r\nHost: 127.0.0.1:${publicPort}\r\nCookie: candidate-probe=synthetic\r\nConnection: close\r\n\r\n`)
  pass('协议相对 返回 4xx', /^HTTP\/1\.1 400/.test(relative), relative.split('\r\n')[0])
  const rogueHost = await raw(publicPort, `GET /lab/ HTTP/1.1\r\nHost: 127.0.0.1:${trapPort}\r\nConnection: close\r\n\r\n`)
  pass('Host 不决定上游', /^HTTP\/1\.1 200/.test(rogueHost), rogueHost.split('\r\n')[0])
  const upgradeAbsolute = await raw(publicPort, `GET http://127.0.0.1:${trapPort}/ws HTTP/1.1\r\nHost: 127.0.0.1:${publicPort}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n`)
  pass('upgrade absolute-form 返回 4xx', /^HTTP\/1\.1 400/.test(upgradeAbsolute), upgradeAbsolute.split('\r\n')[0])
  const upgradeRelative = await raw(publicPort, `GET //127.0.0.1:${trapPort}/ws HTTP/1.1\r\nHost: 127.0.0.1:${publicPort}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n`)
  pass('upgrade 协议相对 返回 4xx', /^HTTP\/1\.1 400/.test(upgradeRelative), upgradeRelative.split('\r\n')[0])
  pass('未登记接收端命中 0 且未收到测试 Cookie', hits.length === before, `hits=${hits.length - before}`)

  // 运行期到期：新 preview，expires 1.2s。
  const expPort = await freePort()
  const expIdp = await freePort()
  const expRaw = { ...buildHandoff(expPort), candidate_id: 'raw-expiry-0001', idp_issuer: `http://127.0.0.1:${expIdp}/realms/raw-expiry`, expires_at: new Date(Date.now() + 1200).toISOString().replace(/\.\d{3}Z$/, 'Z') }
  const expFile = join(temp, 'expiry.json')
  writeFileSync(expFile, JSON.stringify(expRaw), { mode: 0o600 })
  const expPreview = await startIdentityPreview({ handoff: validateHandoff(expRaw), dist, handoffPath: expFile })
  servers.push(expPreview.server)
  await new Promise((r) => setTimeout(r, 1800))
  const expiredStatus = await http(expPort, '/api/v2/users/me')
  pass('到期后拒绝/停止代理', expiredStatus === '' || / (4|5)\d\d /.test(expiredStatus), expiredStatus || 'connection refused')

  // 运行期删除：启动后删 handoff，1.3s 内停止。
  const delPort = await freePort()
  const delIdp = await freePort()
  const delRaw = { ...buildHandoff(delPort), candidate_id: 'raw-delete-0001', idp_issuer: `http://127.0.0.1:${delIdp}/realms/raw-delete` }
  const delFile = join(temp, 'delete.json')
  writeFileSync(delFile, JSON.stringify(delRaw), { mode: 0o600 })
  const delPreview = await startIdentityPreview({ handoff: validateHandoff(delRaw), dist, handoffPath: delFile })
  servers.push(delPreview.server)
  unlinkSync(delFile)
  await new Promise((r) => setTimeout(r, 1300))
  const deletedStatus = await http(delPort, '/api/v2/users/me')
  pass('handoff 删除后停止代理', deletedStatus === '' || / (4|5)\d\d /.test(deletedStatus), deletedStatus || 'connection refused')

  // 运行期替换：换成其他 candidate，1.3s 内停止。
  const repPort = await freePort()
  const repIdp = await freePort()
  const repRaw = { ...buildHandoff(repPort), candidate_id: 'raw-replace-0001', idp_issuer: `http://127.0.0.1:${repIdp}/realms/raw-replace` }
  const repFile = join(temp, 'replace.json')
  writeFileSync(repFile, JSON.stringify(repRaw), { mode: 0o600 })
  const repPreview = await startIdentityPreview({ handoff: validateHandoff(repRaw), dist, handoffPath: repFile })
  servers.push(repPreview.server)
  writeFileSync(repFile, JSON.stringify({ ...repRaw, candidate_id: 'raw-replace-0002' }), { mode: 0o600 })
  await new Promise((r) => setTimeout(r, 1300))
  const replacedStatus = await http(repPort, '/api/v2/users/me')
  pass('handoff 替换后停止代理', replacedStatus === '' || / (4|5)\d\d /.test(replacedStatus), replacedStatus || 'connection refused')
} finally {
  for (const server of servers) {
    if (server.listening) await new Promise((r) => server.close(r))
    server.closeAllConnections?.()
  }
  rmSync(temp, { recursive: true, force: true })
}

if (failed) {
  console.error(`identity proxy raw check: ${failed} failure(s)`)
  process.exit(1)
}
console.log('identity proxy raw check: all assertions passed')
