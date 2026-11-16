#!/usr/bin/env node
// 本机身份候选的“路由边界”实测：真实启动 preview + 两个本次回环 fake 后端，
// 验证静态、最长前缀、Cookie 透传、internal 拒绝。fake 后端只证明路由，
// 不证明登录/OIDC/CSRF；真实浏览器联调必须使用 W2 handoff 与私有 fixtures。
import { createServer } from 'node:http'
import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { readHandoffFile, startIdentityPreview, validateHandoff } from './identity-preview.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const dist = process.env.IDENTITY_DIST ?? resolve(here, '../dist')
let failed = 0
function check(name, condition, detail = '') {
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

function backend(name, handler) {
  return new Promise((ok) => {
    const server = createServer(handler)
    server.listen(0, '127.0.0.1', () => ok({ server, port: server.address().port, name }))
  })
}

const temp = mkdtempSync(join(tmpdir(), 'lab-identity-routing-'))
let preview
let policy
let coder
try {
  const policyPort = await freePort()
  const coderPort = await freePort()
  const idpPort = await freePort()
  policy = await backend('policy', (req, res) => {
    res.writeHead(200, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify({ backend: 'policy', url: req.url, host: req.headers.host }))
  })
  coder = await backend('coder', (req, res) => {
    res.writeHead(200, {
      'Content-Type': 'application/json',
      'Set-Cookie': 'coder_session_token=route-test-only; Path=/; HttpOnly; SameSite=Lax',
    })
    res.end(JSON.stringify({ backend: 'coder', url: req.url, host: req.headers.host }))
  })
  const candidateId = 'routing-test-0001'
  const dir = join(temp, candidateId)
  mkdirSync(dir, { mode: 0o700 })
  chmodSync(dir, 0o700)
  const publicPort = await freePort()
  const handoff = {
    schema_version: 'lab.identity-candidate.v1',
    candidate_id: candidateId,
    source_ref: '83050c8c74d7a30c39e8a4a3583cbff5a6e022fa',
    state: 'backends_ready',
    synthetic: true,
    expires_at: new Date(Date.now() + 3600_000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
    public_origin: `http://127.0.0.1:${publicPort}`,
    coder_api_origin: `http://127.0.0.1:${coder.port}`,
    policy_public_origin: `http://127.0.0.1:${policy.port}`,
    idp_issuer: `http://127.0.0.1:${idpPort}/realms/lab-candidate`,
  }
  const file = join(dir, 'handoff.json')
  writeFileSync(file, JSON.stringify(handoff), { mode: 0o600 })
  chmodSync(file, 0o600)
  const parsed = readHandoffFile(file)
  check('handoff 校验通过', parsed.candidate_id === candidateId)

  preview = await startIdentityPreview({ handoff: parsed, dist })
  const origin = parsed.public_origin
  const get = (path) => fetch(origin + path)

  const lab = await get('/lab/')
  check('静态 /lab/ 200', lab.status === 200)
  const deep = await get('/lab/resources')
  check('深链接回退 200', deep.status === 200)
  const internal = await get('/internal/secret')
  check('internal 明确拒绝', internal.status === 404)

  const policyRes = await get('/api/v2/lab/platform/me?x=1')
  const policyBody = await policyRes.json()
  check('Policy 最长前缀保留完整路径', policyBody.backend === 'policy' && policyBody.url === '/api/v2/lab/platform/me?x=1', policyBody.url)
  check('Policy 代理使用目标 Host', policyBody.host === `127.0.0.1:${policy.port}`, policyBody.host)

  const coderRes = await get('/api/v2/users/me')
  const coderBody = await coderRes.json()
  check('其余 /api/v2 转发官方 Coder', coderBody.backend === 'coder' && coderBody.url === '/api/v2/users/me', coderBody.url)
  check('Cookie 原样透传（不伪造/不改写）', /coder_session_token=route-test-only/.test(coderRes.headers.get('set-cookie') ?? ''))

  const boundary = await get('/api/v2/lab/platformx')
  check('非路径段边界不误送 Policy', (await boundary.json()).backend === 'coder')

  const root = await get('/')
  check('根路径交给官方 Coder（不重定向循环）', root.status === 200 && (await root.json()).backend === 'coder')

  // 后端不可达：仍不退回 fixture，页面/接口返回明确错误。
  const deadPort = await freePort()
  const deadPolicy = await freePort()
  const deadIdp = await freePort()
  const deadPublic = await freePort()
  const dead = {
    ...handoff,
    candidate_id: 'routing-test-dead-0001',
    public_origin: `http://127.0.0.1:${deadPublic}`,
    coder_api_origin: `http://127.0.0.1:${deadPort}`,
    policy_public_origin: `http://127.0.0.1:${deadPolicy}`,
    idp_issuer: `http://127.0.0.1:${deadIdp}/realms/dead`,
  }
  const deadPreview = await startIdentityPreview({ handoff: validateHandoff(dead), dist })
  try {
    const failure = await fetch(dead.public_origin + '/api/v2/users/me')
    const text = await failure.text()
    check('后端故障返回失败而非 fixture', failure.status === 502 && !/Demo basic|演示模式/.test(text), `status=${failure.status}`)
  } finally {
    await new Promise((ok) => deadPreview.server.close(ok))
  }

  const bad = { ...handoff, public_origin: 'http://192.0.2.10:4290' }
  const badFile = join(dir, 'bad.json')
  writeFileSync(badFile, JSON.stringify(bad), { mode: 0o600 })
  let rejected = false
  try {
    readHandoffFile(badFile)
  } catch {
    rejected = true
  }
  check('外部 origin 拒绝', rejected)
} finally {
  if (preview) await new Promise((ok) => preview.server.close(ok))
  for (const item of [policy, coder]) if (item) await new Promise((ok) => item.server.close(ok))
  rmSync(temp, { recursive: true, force: true })
}

if (failed) {
  console.error(`identity routing check: ${failed} failure(s)`)
  process.exit(1)
}
console.log('identity routing check: all boundary assertions passed（登录/OIDC/CSRF 未由本脚本验证）')
