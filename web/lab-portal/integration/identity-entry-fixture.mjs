#!/usr/bin/env node
// 仅用于“未登录中文入口”截图的本地夹具：假后端只返回 401，不提供登录、
// 不设置任何 Cookie。真实联调必须使用 W2 handoff + 私有 browser-fixtures。
import { createServer } from 'node:http'
import { chmodSync, mkdirSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { startIdentityPreview, validateHandoff } from './identity-preview.mjs'

const dist = resolve(process.argv[2] ?? 'dist')
const publicPort = Number(process.argv[3] ?? 4290)
const fixtureRoot = resolve(process.argv[4] ?? 'target/identity-preview-fixture')

function freePort() {
  return new Promise((ok) => {
    const server = createServer()
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port
      server.close(() => ok(port))
    })
  })
}
const unauthorized = (req, res) => {
  res.writeHead(401, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' })
  res.end(JSON.stringify({ code: 'UNAUTHENTICATED', message: 'entry fixture: anonymous' }))
}
const policy = createServer(unauthorized)
const coder = createServer(unauthorized)
await new Promise((ok) => policy.listen(0, '127.0.0.1', ok))
await new Promise((ok) => coder.listen(0, '127.0.0.1', ok))
const idpPort = await freePort()
const candidateId = 'w4-entry-fixture-0001'
const dir = join(fixtureRoot, candidateId)
mkdirSync(dir, { recursive: true, mode: 0o700 })
chmodSync(dir, 0o700)
const handoff = {
  schema_version: 'lab.identity-candidate.v1',
  candidate_id: candidateId,
  source_ref: '83050c8c74d7a30c39e8a4a3583cbff5a6e022fa',
  state: 'backends_ready',
  synthetic: true,
  expires_at: new Date(Date.now() + 3600_000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
  public_origin: `http://127.0.0.1:${publicPort}`,
  coder_api_origin: `http://127.0.0.1:${coder.address().port}`,
  policy_public_origin: `http://127.0.0.1:${policy.address().port}`,
  idp_issuer: `http://127.0.0.1:${idpPort}/realms/w4-entry-fixture`,
}
const file = join(dir, 'handoff.json')
writeFileSync(file, JSON.stringify(handoff), { mode: 0o600 })
chmodSync(file, 0o600)
const parsed = validateHandoff(handoff)
const { server } = await startIdentityPreview({ handoff: parsed, dist })
console.log(`identity-entry-fixture: ${handoff.public_origin}/lab/ （仅 401 入口夹具，未登录）`)
const stop = () => {
  server.close()
  policy.close()
  coder.close()
  process.exit(0)
}
process.on('SIGINT', stop)
process.on('SIGTERM', stop)
