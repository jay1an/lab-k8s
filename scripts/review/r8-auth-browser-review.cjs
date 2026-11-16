// Independent real-browser checks against the retained synthetic candidate only.
const fs = require('node:fs')
const path = require('node:path')
const http = require('node:http')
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
const outputRoot = path.resolve(process.env.REVIEW_OUT || path.join(root, 'target/review-round8'))
fs.mkdirSync(outputRoot, { recursive: true, mode: 0o700 })
const out = fs.mkdtempSync(path.join(outputRoot, 'browser-independent-'))
fs.chmodSync(out, 0o700)
const rows = []
// Serve the newly built front end only inside this isolated QA transport.
// Browser URLs, API traffic, OIDC and cookies still use the real candidate origins.
const reviewDist = process.env.REVIEW_STATIC_DIST && fs.realpathSync(process.env.REVIEW_STATIC_DIST)
if (reviewDist && !reviewDist.startsWith(path.join(root, 'target/') )) throw new Error('QA assets must be below this repository target directory')
async function browserBridge(port) {
  // Optional transport for a remote browser's existing SSH-forwarded port.
  // Only the two verified candidate HTTP origins are reachable; no CONNECT or external forwarding.
  const stats = { portal: 0, idp: 0, rejected: 0, review_assets: 0 }
  const hop = new Set(['connection', 'proxy-connection', 'proxy-authorization', 'keep-alive', 'transfer-encoding', 'upgrade'])
  const server = http.createServer((req, res) => {
    let target
    try {
      if (!req.url.startsWith('http://') || /^http:\/\/[^/?#]*@/.test(req.url)) throw new Error('Absolute URL without userinfo required')
      target = new URL(req.url)
      const originAllowed = target.origin === base.origin || target.origin === idp.origin
      const idpPathAllowed = target.origin !== idp.origin || target.pathname.startsWith(idp.pathname + '/') || target.pathname === idp.pathname || target.pathname.startsWith('/resources/')
      if (!originAllowed || !idpPathAllowed || target.username || target.password || target.hash) throw new Error('Target outside candidate')
    } catch {
      stats.rejected += 1; res.writeHead(410, { 'Content-Type': 'text/plain; charset=utf-8' }); res.end('历史入口已退役；当前连接只用于隔离浏览器验收。'); return
    }
    stats[target.origin === base.origin ? 'portal' : 'idp'] += 1
    if (reviewDist && target.origin === base.origin && target.pathname.startsWith('/lab/') && req.method === 'GET') {
      let asset
      try {
        const relative = decodeURIComponent(target.pathname.slice('/lab/'.length))
        if (relative.split('/').some(s => s === '..' || s === '.')) throw new Error('Invalid asset path')
        asset = path.resolve(reviewDist, relative || 'index.html')
        if (!asset.startsWith(reviewDist + path.sep)) throw new Error('Outside asset directory')
        if (!fs.existsSync(asset) || !fs.statSync(asset).isFile()) {
          if (path.extname(relative)) { res.writeHead(404); res.end(); return }
          asset = path.join(reviewDist, 'index.html')
        }
        asset = fs.realpathSync(asset)
        if (!asset.startsWith(reviewDist + path.sep)) throw new Error('Outside asset directory')
      } catch { res.writeHead(403); res.end(); return }
      const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.woff2': 'font/woff2' }
      stats.review_assets += 1
      res.writeHead(200, { 'Content-Type': types[path.extname(asset)] || 'application/octet-stream', 'Cache-Control': 'no-store' })
      fs.createReadStream(asset).pipe(res); return
    }
    const headers = Object.fromEntries(Object.entries(req.headers).filter(([key]) => !hop.has(key.toLowerCase())))
    headers.host = target.host
    const upstream = http.request(target, { method: req.method, headers }, response => {
      res.writeHead(response.statusCode, Object.fromEntries(Object.entries(response.headers).filter(([key]) => !hop.has(key.toLowerCase()))))
      response.pipe(res)
    })
    upstream.on('error', () => { if (!res.headersSent) res.writeHead(502); res.end('Candidate transport unavailable') })
    req.on('aborted', () => upstream.destroy())
    req.pipe(upstream)
  })
  server.on('connect', (_req, socket) => { stats.rejected += 1; socket.end('HTTP/1.1 403 Forbidden\r\n\r\n') })
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(port, '127.0.0.1', resolve) })
  const timer = setTimeout(() => { server.closeAllConnections(); server.close() }, 360000)
  return { stats, async close() { clearTimeout(timer); server.closeAllConnections(); await new Promise(resolve => server.close(resolve)) } }
}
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
async function login(context, alias, { reportIdentity = true } = {}) {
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
  if (identity.coder !== 200 || identity.lab !== 200 || identity.coderId !== user.coder_user_id || identity.labId !== user.coder_user_id) throw new Error('Synthetic identity mismatch')
  if (reportIdentity) record(alias + '-oidc-uuid', true, { coder: identity.coder, lab: identity.lab, is_admin: identity.isAdmin })
  return page
}
async function completeLogout(page) {
  await page.bringToFront()
  await page.evaluate(() => document.querySelector('.logout-button').click())
  await page.waitForFunction(() => location.pathname.includes('/protocol/openid-connect/logout') || location.pathname === '/lab/signed-out', { timeout: 20000, polling: 100 })
  let current = new URL(page.url())
  if (current.origin === idp.origin) {
    const rejected = await page.evaluate(() => /无效.*跳转|Invalid.*redirect|无效.*重定向/i.test(document.body.innerText))
    if (!rejected) {
      const confirm = await page.$('#kc-logout, [name=confirmLogout]')
      if (confirm) {
        await page.evaluate(() => document.querySelector('#kc-logout, [name=confirmLogout]').click())
        await page.waitForFunction(origin => location.origin === origin && location.pathname === '/lab/signed-out', { timeout: 20000, polling: 100 }, base.origin)
      }
    }
  }
  current = new URL(page.url())
  return current.origin === base.origin && current.pathname === '/lab/signed-out'
}
;(async () => {
  const { pathToFileURL } = require('node:url')
  const { validateHandoff } = await import(pathToFileURL(path.join(root, 'web/lab-portal/integration/identity-preview.mjs')).href)
  validateHandoff(handoff)
  const browser = await puppeteer.connect({ browserURL: process.env.CDP_URL || 'http://127.0.0.1:9222', protocolTimeout: 30000 })
  let bridge, member, admin
  try {
    let contextOptions
    if (process.env.REVIEW_BRIDGE_PORT) {
      const port = Number(process.env.REVIEW_BRIDGE_PORT)
      if (port !== 4302) throw new Error('This review transport is limited to the expired 4302 forwarding slot')
      bridge = await browserBridge(port)
      contextOptions = { proxyServer: `http://127.0.0.1:${port}`, proxyBypassList: ['<-loopback>'] }
    }
    member = await browser.createBrowserContext(contextOptions)
    admin = await browser.createBrowserContext(contextOptions)
    const page = await login(member, 'member')
    const other = await login(admin, 'admin')
    await page.goto(base.origin + '/lab/signed-out', { waitUntil: 'networkidle2' })
    const before = await me(page)
    const saysSignedOut = await page.evaluate(() => document.querySelector('h1')?.textContent.trim() === '已退出登录')
    record('signed-out-page-does-not-claim-active-session-ended', !(saysSignedOut && (before.coder === 200 || before.lab === 200)),
      { claims_signed_out: saysSignedOut, coder: before.coder, lab: before.lab })
    await page.screenshot({ path: path.join(out, 'signed-out-with-active-session.png') })
    await page.bringToFront()
    await page.goto(base.origin + '/lab/', { waitUntil: 'networkidle2' })
    const second = await member.newPage()
    await second.goto(base.origin + '/lab/', { waitUntil: 'networkidle2' })
    await page.bringToFront()
    console.log(JSON.stringify({ stage: 'click-logout' }))
    const completed = await completeLogout(page)
    const body = await page.evaluate(() => document.body.innerText)
    const destination = new URL(page.url())
    const rejected = /无效.*跳转|Invalid.*redirect|无效.*重定向/i.test(body)
    record('idp-end-session-completes', completed,
      { returned_to_portal: destination.origin === base.origin, redirect_rejected: rejected })
    if (completed) {
      await page.waitForFunction(() => document.querySelector('h1')?.textContent.trim() === '已退出登录', { timeout: 10000, polling: 100 })
      await page.reload({ waitUntil: 'networkidle2' })
      record('confirmed-logout-survives-refresh', await page.evaluate(() => document.querySelector('h1')?.textContent.trim() === '已退出登录'), {})
    }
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
    if (process.env.REVIEW_ADMIN_LOGOUT === 'true') {
      await other.bringToFront()
      await other.goto(base.origin + '/lab/', { waitUntil: 'networkidle2' })
      const adminCompleted = await completeLogout(other)
      const identity = adminCompleted ? await me(other) : null
      record('admin-complete-logout', adminCompleted && identity.coder === 401 && identity.lab === 401,
        { returned_to_portal: adminCompleted, coder: identity?.coder, lab: identity?.lab })
      if (adminCompleted) {
        await other.evaluate(() => document.querySelector('a.btn-primary').click())
        await other.waitForSelector('input[name=password]', { timeout: 20000 })
        record('admin-relogin-requires-password', new URL(other.url()).origin === idp.origin, {})
      }
    }
    if (process.env.REVIEW_UNKNOWN_SESSION === 'true' && completed) {
      // Another tab logs in again; the older signed-out tab still has its completed marker.
      await login(member, 'member', { reportIdentity: false })
      await page.bringToFront()
      await page.setRequestInterception(true)
      const injectUnavailable = request => {
        const url = new URL(request.url())
        if (url.origin === base.origin && url.pathname === '/api/v2/lab/platform/me') {
          request.respond({ status: 503, contentType: 'application/json', body: '{"code":"UPSTREAM_UNAVAILABLE","message":"review fault injection"}' })
        } else request.continue()
      }
      page.on('request', injectUnavailable)
      await page.reload({ waitUntil: 'networkidle2' })
      const actual = await me(page)
      const claims = await page.evaluate(() => document.querySelector('h1')?.textContent.trim() === '已退出登录')
      const unknown = await page.evaluate(() => document.body.innerText.includes('无法确认当前登录状态'))
      record('old-logout-marker-with-active-cookie-and-api-error', !claims && unknown && actual.coder === 200 && actual.lab === 503,
        { claims_signed_out: claims, actual_coder: actual.coder, fault_injected_lab: actual.lab })
      await page.screenshot({ path: path.join(out, 'signed-out-api-error-with-active-cookie.png') })
      page.off('request', injectUnavailable)
      await page.setRequestInterception(false)
      await page.evaluate(() => [...document.querySelectorAll('button')].find(b => b.textContent.includes('重试')).click())
      await page.waitForFunction(() => document.body.innerText.includes('当前仍处于登录状态'), { timeout: 10000 })
      const retry = await me(page)
      record('unknown-session-retry-observes-real-active-session', retry.coder === 200 && retry.lab === 200,
        { coder: retry.coder, lab: retry.lab })
      await page.screenshot({ path: path.join(out, 'signed-out-api-recovered-active-cookie.png') })
    }
  } finally {
    if (member) await member.close()
    if (admin) await admin.close()
    await browser.disconnect()
    if (bridge) await bridge.close()
    const summary = { real_browser: true, credentials_only_typed_at_verified_candidate_idp: true,
      browser_context_transport: bridge?.stats ?? null, system_browser_proxy_changed: false,
      review_static_dist: reviewDist || null, live_preview_modified: false,
      passed: rows.filter(r => r.passed).length, failed: rows.filter(r => !r.passed).length, rows }
    fs.writeFileSync(path.join(out, 'review.json'), JSON.stringify(summary, null, 2), { mode: 0o600 })
    console.log(JSON.stringify({ out, passed: summary.passed, failed: summary.failed }))
    if (summary.failed) process.exitCode = 1
  }
})().catch(error => {
  const safe = String(error.message).replace(/https?:\/\/[^\s]+/g, value => { try { const u = new URL(value); return u.origin + u.pathname } catch { return '[URL redacted]' } })
  console.error(safe); process.exitCode = 1
})
