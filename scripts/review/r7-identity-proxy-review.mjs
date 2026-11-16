// Real local HTTP requests to the submitted proxy; no external host or real credential.
import { createServer, request } from 'node:http'
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { resolve, join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { setTimeout as delay } from 'node:timers/promises'

const root = resolve(import.meta.dirname, '../..')
const worker = await import(pathToFileURL(join(root, 'web/lab-portal/integration/identity-preview.mjs')))
const base = join(root, 'target/review-round7')
mkdirSync(base, { recursive: true, mode: 0o700 })
const out = mkdtempSync(join(base, 'proxy-'))
const observations = []
const servers = []
const trapHits = []
const observe = (caseName, passed, evidence = {}) => observations.push({ case: caseName, passed, evidence })
async function server(label, hits) {
  const instance = createServer((req, res) => {
    if (hits) hits.push({ cookie: req.headers.cookie, path: req.url })
    res.end(label)
  })
  await new Promise((done) => instance.listen(0, '127.0.0.1', done))
  servers.push(instance)
  return instance
}
const port = (s) => s.address().port
const get = (p, path) => new Promise((done, reject) => {
  const req = request({ hostname: '127.0.0.1', port: p, path, headers: { Cookie: 'candidate-probe=synthetic' } }, (res) => {
    let body = ''
    res.on('data', (chunk) => { body += chunk })
    res.on('end', () => done({ status: res.statusCode, body }))
  })
  req.on('error', reject)
  req.end()
})
let preview
try {
  const coder = await server('expected-coder')
  const policy = await server('expected-policy')
  const trap = await server('unregistered-loopback-trap', trapHits)
  const idp = await server('unused-idp')
  const reserve = await server('reserved')
  const publicPort = port(reserve)
  await new Promise((done) => reserve.close(done))
  const raw = {
    schema_version: 'lab.identity-candidate.v1', candidate_id: 'candidate-review-local', source_ref: '91df6d1',
    state: 'backends_ready', synthetic: true, expires_at: new Date(Date.now() + 1800).toISOString(),
    public_origin: `http://127.0.0.1:${publicPort}`, coder_api_origin: `http://127.0.0.1:${port(coder)}`,
    policy_public_origin: `http://127.0.0.1:${port(policy)}`, idp_issuer: `http://127.0.0.1:${port(idp)}/realms/review`,
  }
  const handoff = worker.validateHandoff(raw)
  const dist = join(out, 'dist')
  mkdirSync(join(dist, 'assets'), { recursive: true, mode: 0o700 })
  writeFileSync(join(dist, 'index.html'), '<html>routing review only</html>', { mode: 0o600 })
  writeFileSync(join(dist, 'assets', 'marker.js'), '/* 回环身份候选 */', { mode: 0o600 })
  preview = (await worker.startIdentityPreview({ handoff, dist })).server
  const normal = await get(publicPort, '/api/v2/users/me')
  observe('normal-origin-form-hits-fixed-coder', normal.body === 'expected-coder')
  for (const [name, path] of [
    ['absolute-form', `http://127.0.0.1:${port(trap)}/probe-absolute`],
    ['scheme-relative', `//127.0.0.1:${port(trap)}/probe-relative`],
  ]) {
    const before = trapHits.length
    const response = await get(publicPort, path)
    observe(name + '-cannot-change-proxy-destination', trapHits.length === before,
      { status: response.status, trap_requests: trapHits.length - before, synthetic_cookie_forwarded: trapHits.slice(before).some((h) => h.cookie === 'candidate-probe=synthetic') })
  }
  let rejected = false
  try { worker.validateHandoff({ ...raw, public_origin: `http://@127.0.0.1:${publicPort}` }) } catch { rejected = true }
  observe('empty-userinfo-is-rejected', rejected)
  await delay(1900)
  let expired
  try {
    expired = await get(publicPort, '/api/v2/users/me')
  } catch (error) {
    if (!['ECONNREFUSED', 'ECONNRESET'].includes(error.code)) throw error
    expired = { status: 0, stopped: true }
  }
  observe('running-preview-retires-at-handoff-expiry', expired.stopped || expired.status >= 400, { status: expired.status, still_forwarded: expired.body === 'expected-coder' })
} finally {
  if (preview) await new Promise((done) => preview.close(done))
  for (const instance of servers) if (instance.listening) await new Promise((done) => instance.close(done))
}
writeFileSync(join(out, 'review.json'), JSON.stringify({ observations }, null, 2), { mode: 0o600 })
console.log(JSON.stringify({ out, passed: observations.filter((o) => o.passed).length, failed: observations.filter((o) => !o.passed).length }))
process.exitCode = observations.every((o) => o.passed) ? 0 : 1
