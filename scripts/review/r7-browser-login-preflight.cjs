// Invoke the submitted login function with a fake page, before any credential is typed.
// This is a JS runtime preflight, never a real browser or authentication result.
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const root = path.resolve(__dirname, '../..')
const sourcePath = path.join(root, 'web/lab-portal/integration/identity-browser-check.cjs')
const raw = fs.readFileSync(sourcePath, 'utf8')
const entry = raw.lastIndexOf('\nmain()\n')
if (entry < 0) throw new Error('Could not locate submitted main entry point')
const sandbox = {
  require: (name) => name === 'puppeteer-core' ? {} : require(name),
  process: { env: {}, exitCode: 0 }, console,
  setTimeout, URL,
}
vm.createContext(sandbox)
vm.runInContext(raw.slice(0, entry) + '\nglobalThis.reviewLogin = login;', sandbox, { filename: sourcePath })
let evaluations = 0
let typed = false
const reachedGuard = new Error('review stopped after credential guard')
const page = {
  goto: async () => {}, screenshot: async () => {}, click: async () => {}, waitForSelector: async () => {},
  url: () => 'http://127.0.0.1:4381/realms/review/protocol/openid-connect/auth',
  evaluate: async () => {
    evaluations += 1
    if (evaluations === 1) return { heading: '需要登录', banner: '回环身份候选', href: '/login?redirect=%2Flab%2F' }
    if (evaluations === 2) return undefined
    return '用户名 密码 登录'
  },
  type: async () => { typed = true; throw reachedGuard },
}
;(async () => {
  let error
  try { await sandbox.reviewLogin(page, { username: 'synthetic', password: 'xxxxx' }, { shot: false, handoff: { idp_issuer: 'http://127.0.0.1:4381/realms/review' } }) }
  catch (failure) { error = failure }
  const passed = typed && error === reachedGuard
  const out = fs.mkdtempSync(path.join(root, 'target/review-round7/browser-preflight-'))
  const result = { passed, real_browser: false, mock_type_reached: typed, real_credential_typed: false, error_type: error?.name, error_message: error?.message }
  fs.writeFileSync(path.join(out, 'review.json'), JSON.stringify(result, null, 2), { mode: 0o600 })
  console.log(JSON.stringify({ out, ...result }))
  process.exitCode = passed ? 0 : 1
})().catch((error) => { console.error(error.message); process.exitCode = 1 })
