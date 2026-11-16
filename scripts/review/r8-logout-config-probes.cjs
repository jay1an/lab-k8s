// Evaluate the submitted TypeScript without network access. Synthetic configuration only.
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const root = path.resolve(__dirname, '../..')
const esbuild = require(path.join(root, 'web/lab-portal/node_modules/esbuild'))
const out = fs.mkdtempSync(path.join(root, 'target/review-round8/logout-config-'))
fs.chmodSync(out, 0o700)
const origin = 'http://127.0.0.1:4302'
const valid = {
  schema_version: 'lab.identity-runtime.v1', issuer: 'http://127.0.0.1:32961/realms/lab-candidate',
  client_id: 'coder', end_session_endpoint: 'http://127.0.0.1:32961/realms/lab-candidate/protocol/openid-connect/logout',
  post_logout_redirect_uri: `${origin}/lab/signed-out`,
}
const rows = []
async function moduleWith(env = {}, fetch = async () => ({ ok: false })) {
  const result = await esbuild.build({ entryPoints: [path.join(root, 'web/lab-portal/src/lib/identityConfig.ts')],
    bundle: true, write: false, format: 'cjs', platform: 'node', define: { 'import.meta.env': JSON.stringify(env) } })
  const sandbox = { module: { exports: {} }, URL, window: { location: { origin } }, fetch }
  vm.runInNewContext(result.outputFiles[0].text, sandbox)
  return sandbox.module.exports
}
function record(name, passed, accepted, expected) {
  const row = { name, passed, actual_accepted: accepted, expected }; rows.push(row); console.log(JSON.stringify(row))
}
;(async () => {
  const mod = await moduleWith()
  for (const [name, value, expected] of [
    ['valid-current-config', valid, true],
    ['unknown-https-issuer-and-endpoint', { ...valid, issuer: 'https://other.lab.invalid/realms/other',
      end_session_endpoint: 'https://other.lab.invalid/realms/other/protocol/openid-connect/logout' }, false],
    ['empty-userinfo-post', { ...valid, post_logout_redirect_uri: 'http://@127.0.0.1:4302/lab/signed-out' }, false],
    ['external-post', { ...valid, post_logout_redirect_uri: 'https://other.lab.invalid/lab/signed-out' }, false],
  ]) {
    let accepted = true
    try { mod.validateIdentityConfig(value) } catch { accepted = false }
    record(name, accepted === expected, accepted, expected ? 'accept' : 'reject')
  }
  const env = { VITE_IDP_ISSUER: valid.issuer, VITE_IDP_CLIENT_ID: valid.client_id,
    VITE_IDP_END_SESSION_ENDPOINT: valid.end_session_endpoint, VITE_IDP_POST_LOGOUT_REDIRECT: valid.post_logout_redirect_uri }
  const fallback = await moduleWith(env, async () => ({ ok: true, json: async () => ({ schema_version: 'invalid' }) }))
  let accepted = true
  try { await fallback.loadIdentityRuntimeConfig() } catch { accepted = false }
  record('invalid-published-config-does-not-fall-back', !accepted, accepted, 'reject published invalid config')
  const summary = { passed: rows.filter(r => r.passed).length, failed: rows.filter(r => !r.passed).length,
    real_browser: false, network_requests: 0, rows }
  fs.writeFileSync(path.join(out, 'review.json'), JSON.stringify(summary, null, 2), { mode: 0o600 })
  console.log(JSON.stringify({ out, passed: summary.passed, failed: summary.failed }))
  process.exitCode = summary.failed ? 1 : 0
})().catch(error => { console.error(error.message); process.exitCode = 1 })
