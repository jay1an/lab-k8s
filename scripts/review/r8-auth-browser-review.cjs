// Independent real-browser checks against the retained synthetic candidate only.
const fs = require('node:fs')
const path = require('node:path')
const puppeteer = require(process.env.PUPPETEER_MODULE || '/tmp/w4capture/node_modules/puppeteer-core')
const root = path.resolve(__dirname, '../..')
const source = '/home/jay1an/coder/worktrees/w2-round6-auth-evidence/target/identity-candidate/cand-2ab85f2588'
function readPrivate(file) {
  if (!path.isAbsolute(file) || (fs.statSync(path.dirname(file)).mode & 0o777) !== 0o700 || (fs.statSync(file).mode & 0o777) !== 0o600) throw new Error('Private handoff permissions invalid')
  return JSON.parse(fs.readFileSync(file, 'utf8'))
}
const handoff = readPrivate(process.env.HANDOFF || path.join(source, 'handoff.json'))
const fixtures = readPrivate(process.env.FIXTURES || path.join(source, 'browser-fixtures.json'))
if (fixtures.candidate_id !== handoff.candidate_id || handoff.synthetic !== true ||
    handoff.state !== 'backends_ready' || Date.parse(handoff.expires_at) <= Date.now()) throw new Error('Candidate handoff mismatch or expiry')
const base = new URL(handoff.public_origin)
const idp = new URL(handoff.idp_issuer)
if (process.env.IDENTITY_BASE && base.origin !== new URL(process.env.IDENTITY_BASE).origin) throw new Error('Expected public origin mismatch')
const out = fs.mkdtempSync(path.join(root, 'target/review-round8/browser-independent-'))
fs.chmodSync(out, 0o700)
const rows = []
function record(name, passed, evidence) {
  const row = { name, passed, ...evidence }; rows.push(row); console.log(JSON.stringify(row))
}
async function me(page) {
  if (new URL(page.url()).origin !== base.origin) throw new Error('API probe requires candidate origin')
  return page.evaluate(async () => {
    const coder = await fetch('/api/v2/users/me', { cache: 'no-store' })
    const lab = await fetch('/api/v2/lab/platform/me', { cache: 'no-store' })
    const c = await coder.json(); const l = await lab.json()
    return { coder: coder.status, lab: lab.status, coderId: c.id, labId: l.subject?.coder_user_id, isAdmin: l.subject?.is_admin }
  })
}
async function login(context, alias) {
  const user = fixtures.users.find(u => u.alias === alias)
  if (!user) throw new Error('Missing private synthetic fixture')
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  page.setDefaultNavigationTimeout(20000)
  await page.goto(base.origin + '/lab/', { waitUntil: 'networkidle2' })
  const href = await page.$eval('a.btn-primary', a => a.getAttribute('href'))
  if (!href.startsWith('/api/v2/users/oidc/callback?redirect=')) throw new Error('Entry did not use the official direct OIDC path')
  await page.click('a.btn-primary')
  await page.waitForSelector('input[name=username]', { timeout: 20000 })
  const current = new URL(page.url())
  if (current.origin !== idp.origin || current.pathname !== idp.pathname + '/protocol/openid-connect/auth') throw new Error('Refusing to type credentials outside the exact candidate IdP')
  await page.type('input[name=username]', user.username)
  await page.type('input[name=password]', user.password)
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle2', timeout: 30000 }),
    page.evaluate(() => document.querySelector('input[type=submit],button[type=submit]').click()),
  ])
  await page.waitForFunction(() => location.pathname.startsWith('/lab/'), { timeout: 20000 })
  const identity = await me(page)
  record(alias + '-oidc-uuid', identity.coder === 200 && identity.lab === 200 && identity.coderId === user.coder_user_id && identity.labId === user.coder_user_id,
    { coder: identity.coder, lab: identity.lab, is_admin: identity.isAdmin })
  return page
}
;(async () => {
  const { pathToFileURL } = require('node:url')
  const { validateHandoff } = await import(pathToFileURL(path.join(root, 'web/lab-portal/integration/identity-preview.mjs')).href)
  validateHandoff(handoff)
  const browser = await puppeteer.connect({ browserURL: process.env.CDP_URL || 'http://127.0.0.1:9222', protocolTimeout: 30000 })
  const member = await browser.createBrowserContext()
  const admin = await browser.createBrowserContext()
  try {
    const page = await login(member, 'member')
    const other = await login(admin, 'admin')
    await page.goto(base.origin + '/lab/signed-out', { waitUntil: 'networkidle2' })
    const before = await me(page)
    const saysSignedOut = await page.evaluate(() => document.body.innerText.includes('已退出登录'))
    record('signed-out-page-does-not-claim-active-session-ended', !(saysSignedOut && (before.coder === 200 || before.lab === 200)),
      { claims_signed_out: saysSignedOut, coder: before.coder, lab: before.lab })
    await page.screenshot({ path: path.join(out, 'signed-out-with-active-session.png') })
    await page.bringToFront()
    await page.goto(base.origin + '/lab/', { waitUntil: 'networkidle2' })
    const second = await member.newPage()
    await second.goto(base.origin + '/lab/', { waitUntil: 'networkidle2' })
    await page.bringToFront()
    console.log(JSON.stringify({ stage: 'click-logout' }))
    await page.evaluate(() => document.querySelector('.logout-button').click())
    await page.waitForFunction(() => location.pathname.endsWith('/protocol/openid-connect/logout') || location.pathname === '/lab/signed-out', { timeout: 20000, polling: 100 })
    const body = await page.evaluate(() => document.body.innerText)
    const destination = new URL(page.url())
    const rejected = /无效.*跳转|Invalid.*redirect|无效.*重定向/i.test(body)
    record('idp-end-session-completes', destination.origin === base.origin && destination.pathname === '/lab/signed-out',
      { returned_to_portal: destination.origin === base.origin, redirect_rejected: rejected })
    const after = await me(second)
    record('coder-and-lab-current-cookie-revoked', after.coder === 401 && after.lab === 401, { coder: after.coder, lab: after.lab })
    const b = await me(other)
    record('independent-admin-unaffected', b.coder === 200 && b.lab === 200, { coder: b.coder, lab: b.lab })
    await second.reload({ waitUntil: 'networkidle2' })
    await second.bringToFront()
    await second.evaluate(() => document.querySelector('a.btn-primary').click())
    await new Promise(resolve => setTimeout(resolve, 1500))
    const form = Boolean(await second.$('input[name=password]'))
    const current = new URL(second.url())
    record('relogin-requires-password', form && current.origin === idp.origin, { password_form_visible: form, auto_returned_to_portal: current.origin === base.origin })
  } finally {
    await member.close(); await admin.close(); await browser.disconnect()
    const summary = { real_browser: true, credentials_only_typed_at_verified_candidate_idp: true,
      passed: rows.filter(r => r.passed).length, failed: rows.filter(r => !r.passed).length, rows }
    fs.writeFileSync(path.join(out, 'review.json'), JSON.stringify(summary, null, 2), { mode: 0o600 })
    console.log(JSON.stringify({ out, passed: summary.passed, failed: summary.failed }))
    if (summary.failed) process.exitCode = 1
  }
})().catch(error => {
  const safe = String(error.message).replace(/https?:\/\/[^\s]+/g, value => { try { const u = new URL(value); return u.origin + u.pathname } catch { return '[URL redacted]' } })
  console.error(safe); process.exitCode = 1
})
