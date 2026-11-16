#!/usr/bin/env node
// 真实浏览器（CDP）身份候选联调：
//   IDENTITY_BASE=http://127.0.0.1:4291 HANDOFF=/abs/handoff.json \
//   FIXTURES=/abs/browser-fixtures.json node integration/identity-browser-check.cjs
// 凭据只从 0600 fixtures 读取，不打印密码/URL query。当前 W2 后端若拒绝 OIDC
// （合成用户 login type=password），脚本以 exit 2 报告阻塞，不伪造成功。
const fs = require('node:fs')
const path = require('node:path')
const puppeteer = require(process.env.PUPPETEER_MODULE || 'puppeteer-core')

const base = process.env.IDENTITY_BASE || 'http://127.0.0.1:4291'
const handoffPath = process.env.HANDOFF
const fixturesPath = process.env.FIXTURES
const cdp = process.env.CDP_URL || 'http://127.0.0.1:9222'
const shots = path.resolve(process.env.OUT || 'target/review-round7/browser-out')
const userAlias = process.env.IDENTITY_USER || 'member'

function fail(message) {
  throw new Error(message)
}
function blocked(message) {
  console.error(`identity-browser-check: BLOCKED ${message}`)
  process.exitCode = 2
}

async function login(page, user, { shot = true, handoff } = {}) {
  if (!handoff?.idp_issuer) throw new Error('login 缺少已校验的 handoff')
  await page.goto(`${base}/lab/resources`, { waitUntil: 'networkidle2', timeout: 30000 })
  const entry = await page.evaluate(() => ({
    heading: document.querySelector('h1')?.textContent?.trim() ?? '',
    banner: document.querySelector('.preview-banner')?.textContent ?? '',
    href: document.querySelector('a.btn-primary')?.getAttribute('href') ?? '',
  }))
  if (entry.heading !== '需要登录') fail(`匿名入口标题异常：${entry.heading}`)
  if (!entry.banner.includes('回环身份候选')) fail('缺少身份候选横幅')
  if (!entry.href.startsWith('/api/v2/users/oidc/callback?redirect=')) fail(`登录链接不是统一 OIDC 入口：${entry.href}`)
  if (shot) await page.screenshot({ path: path.join(shots, '22-identity-entry.png') })

  await page.click('a.btn-primary')
  // 统一入口直接走官方 OIDC callback，应直接到本次 IdP；若停在 Coder 多选登录页则失败。
  await page.waitForFunction(
    (issuer) => window.location.origin === new URL(issuer).origin,
    { timeout: 20000 },
    handoff.idp_issuer,
  ).catch(() => fail('登录未直接到达本次 IdP'))
  await page.waitForSelector('input[name=username]', { timeout: 20000 })
  const idp = new URL(handoff.idp_issuer)
  const current = new URL(page.url())
  if (current.origin !== idp.origin) fail(`当前登录页不是本次 IdP origin：${current.origin}`)
  if (!current.pathname.startsWith(idp.pathname + '/protocol/openid-connect/auth')) fail('当前登录页不是本次 IdP realm 的授权端点')
  const idpText = await page.evaluate(() => document.body.innerText)
  if (!/[\u4e00-\u9fff]/.test(idpText)) fail('IdP 登录页未显示中文配置')
  if (!/密码|Password/i.test(idpText)) fail('IdP 登录页缺少密码字段说明')
  if (shot) await page.screenshot({ path: path.join(shots, '23-identity-idp-login.png') })
  await page.type('input[name=username]', user.username, { delay: 15 })
  await page.type('input[name=password]', user.password, { delay: 15 })
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle2', timeout: 30000 }).catch(() => {}),
    page.evaluate(() => document.querySelector('input[type=submit],button[type=submit]').click()),
  ])
  await new Promise((resolve) => setTimeout(resolve, 2000))
  const body = await page.evaluate(() => document.body.innerText)
  if (/Incorrect login type/i.test(body)) {
    if (shot) await page.screenshot({ path: path.join(shots, '23-identity-oidc-blocked.png') })
    blocked('Coder OIDC 回调拒绝：合成用户 login type 是 password，不是 oidc（W2 后端阻塞）')
    return false
  }
  return true
}

async function api(page, method, path, { csrf, body } = {}) {
  return page.evaluate(async ({ method, path, csrf, body }) => {
    const headers = { Accept: 'application/json' }
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    if (csrf !== undefined) headers['X-Lab-CSRF'] = csrf
    const response = await fetch(path, {
      method,
      headers,
      credentials: 'same-origin',
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    return { status: response.status, json: await response.json().catch(() => null) }
  }, { method, path, csrf, body })
}

async function completeKeycloakLogout(page, handoff) {
  await page.waitForFunction(
    (issuer) => window.location.origin === new URL(issuer).origin,
    { timeout: 20000 },
    handoff.idp_issuer,
  ).catch(() => fail('退出未离开门户到本次 IdP'))
  const text = await page.evaluate(() => document.body.innerText)
  if (/无效的跳转链接|Invalid redirect|Invalid redirect uri/i.test(text)) {
    if (process.env.OUT) await page.screenshot({ path: path.join(shots, '27-identity-logout-redirect-blocked.png') })
    blocked('IdP 拒绝 post_logout_redirect_uri（W2 尚未登记固定退出回跳）')
    return false
  }
  const clicked = await page.evaluate(() => {
    const target = [...document.querySelectorAll('a,button,input[type=submit]')].find((item) =>
      /退出登录|退出|登出|Logout|Sign out/i.test(item.innerText || item.value || ''),
    )
    if (!target) return false
    target.click()
    return true
  })
  if (clicked) await page.waitForNavigation({ waitUntil: 'networkidle2', timeout: 20000 }).catch(() => {})
  await page.waitForFunction(
    () => window.location.pathname.endsWith('/signed-out') || document.body.innerText.includes('已退出登录'),
    { timeout: 20000 },
  ).catch(() => fail('IdP 退出后未回到 /lab/signed-out'))
  return true
}

async function main() {
  fs.mkdirSync(shots, { recursive: true })
  if (!handoffPath || !fixturesPath) {
    console.error('set HANDOFF and FIXTURES (absolute paths)')
    process.exit(2)
  }
  const handoff = JSON.parse(fs.readFileSync(handoffPath, 'utf8'))
  const handoffDir = fs.statSync(path.dirname(handoffPath))
  const handoffStat = fs.statSync(handoffPath)
  if ((handoffDir.mode & 0o777) !== 0o700) fail('handoff 目录不是 0700')
  if ((handoffStat.mode & 0o777) !== 0o600) fail('handoff 文件不是 0600')
  const fixturesDir = fs.statSync(path.dirname(fixturesPath))
  const fixturesStat = fs.statSync(fixturesPath)
  if ((fixturesDir.mode & 0o777) !== 0o700) fail('fixtures 目录不是 0700')
  if ((fixturesStat.mode & 0o777) !== 0o600) fail('fixtures 文件不是 0600')
  const fixtures = JSON.parse(fs.readFileSync(fixturesPath, 'utf8'))
  if (fixtures.candidate_id !== handoff.candidate_id) fail('fixtures 与 handoff candidate_id 不一致')
  const user = fixtures.users.find((item) => item.alias === userAlias)
  if (!user) fail(`fixtures 缺少 ${userAlias}`)
  if (new URL(base).origin !== new URL(handoff.public_origin).origin) fail('IDENTITY_BASE 必须与 handoff public_origin 完整一致')

  const browser = await puppeteer.connect({ browserURL: cdp })
  const context = await browser.createBrowserContext()
  const page = await context.newPage()
  await page.setViewport({ width: 1200, height: 850 })
  try {
    const loggedIn = await login(page, user, { handoff })
    if (!loggedIn) return
    if (!page.url().startsWith(`${base}/lab/`)) fail(`登录后未回到 Lab：${new URL(page.url()).pathname}`)
    await page.screenshot({ path: path.join(shots, '24-identity-success.png') })

    const ids = await page.evaluate(async () => {
      const headers = { Accept: 'application/json' }
      const coder = await fetch('/api/v2/users/me', { headers, credentials: 'same-origin' }).then((r) => r.json())
      const lab = await fetch('/api/v2/lab/platform/me', { headers, credentials: 'same-origin' }).then((r) => r.json())
      return { coder: coder.id ?? coder.user_id, lab: lab.subject?.coder_user_id, admin: lab.subject?.is_admin, csrf: lab.csrf_token }
    })
    if (ids.coder !== user.coder_user_id || ids.lab !== user.coder_user_id) {
      fail(`Coder/Lab UUID 不一致：coder=${ids.coder} lab=${ids.lab}`)
    }
    if (ids.admin !== false) fail('member 的 Lab me 不应是管理员')
    const memberAdminLink = await page.$eval('a[href$="/admin/approvals"]', (node) => node.textContent).catch(() => null)
    if (memberAdminLink) fail('member 页面出现管理员菜单')
    const memberAdmin = await api(page, 'GET', '/api/v2/lab/platform/admin/requests')
    if (memberAdmin.status !== 403) fail(`member 管理 API 未拒绝：${memberAdmin.status}`)
    await page.reload({ waitUntil: 'networkidle2' })
    if (!(await page.evaluate(() => document.body.innerText)).includes('总览')) fail('刷新后身份未保持')
    if (!ids.csrf) fail('Lab /me 未返回 CSRF token')

    if (user.lab_admin) fail('member fixture 不应是 Lab 管理员')
    const createBody = {
      pool: 'gpu-standard',
      spec: { cpu_millicores: 2000, memory_bytes: 2147483648, gpu_standard: 1, gpu_premium: 0 },
      duration_seconds: 3600,
      reason: 'R7 browser CSRF check',
    }
    const missing = await api(page, 'POST', '/api/v2/lab/platform/requests', { body: createBody })
    if (missing.status !== 403) fail(`缺失 CSRF 未被拒绝：${missing.status}`)
    const wrong = await api(page, 'POST', '/api/v2/lab/platform/requests', { csrf: 'x'.repeat(64), body: createBody })
    if (wrong.status !== 403) fail(`错误 CSRF 未被拒绝：${wrong.status}`)
    const created = await api(page, 'POST', '/api/v2/lab/platform/requests', { csrf: ids.csrf, body: createBody })
    if (created.status !== 201 || !created.json?.id) fail(`正确 CSRF 未创建申请：${created.status}`)
    const requestId = created.json.id
    const cancelled = await api(page, 'POST', `/api/v2/lab/platform/requests/${requestId}/cancel`, {
      csrf: ids.csrf,
      body: { reason: 'R7 browser CSRF check' },
    })
    if (cancelled.status !== 200 || cancelled.json?.status !== 'CANCELLED') fail(`取消申请未变为 CANCELLED：${cancelled.status}/${cancelled.json?.status}`)
    console.log(`identity-browser-check: CSRF missing=${missing.status} wrong=${wrong.status} create=${created.status} cancel=${cancelled.status}/${cancelled.json.status}`)

    const internal = await page.goto(`${base}/internal/secret`, { waitUntil: 'domcontentloaded' })
    if (internal?.status() !== 404) fail(`internal 未拒绝：${internal?.status()}`)

    const external = await page.goto(`${base}/login?redirect=https%3A%2F%2Fexample.invalid%2F`, { waitUntil: 'networkidle2' })
    if (external && new URL(page.url()).origin !== new URL(base).origin) fail('外部回跳离开了允许 origin')

    await page.goto(`${base}/lab/signed-out`, { waitUntil: 'networkidle2' })
    const activeSignedOut = await page.evaluate(() => document.body.innerText)
    if (activeSignedOut.includes('已退出登录') || !activeSignedOut.includes('当前仍处于登录状态')) {
      fail('有效会话访问 signed-out 未按实际状态提示')
    }
    await page.goto(`${base}/lab/`, { waitUntil: 'networkidle2' })
    // 同浏览器第二标签页：退出后应同步失效。
    const secondTab = await context.newPage()
    await secondTab.goto(`${base}/lab/`, { waitUntil: 'networkidle2' })
    const logoutButton = await page.$('.logout-button')
    if (!logoutButton) fail('已登录页面缺少退出登录按钮')
    await page.evaluate(() => document.querySelector('.logout-button').click())
    if (!(await completeKeycloakLogout(page, handoff))) return
    if (!(await page.evaluate(() => document.body.innerText)).includes('已退出登录')) fail('退出后未显示中文已退出登录')
    if ((await page.evaluate(() => document.body.innerText)).includes('连接服务')) fail('退出后仍显示已登录内容')
    await page.screenshot({ path: path.join(shots, '26-identity-signed-out.png') })
    await new Promise((resolve) => setTimeout(resolve, 600))
    const tabText = await secondTab.evaluate(() => document.body.innerText)
    if (/连接服务在线|总览/.test(tabText) && !tabText.includes('已退出登录')) fail('第二标签页未失效')
    await secondTab.close()

    const meAfter = await page.evaluate(async () => {
      const coder = await fetch('/api/v2/users/me', { credentials: 'same-origin' })
      const lab = await fetch('/api/v2/lab/platform/me', { credentials: 'same-origin' })
      return { coder: coder.status, lab: lab.status }
    })
    if (meAfter.coder !== 401 || meAfter.lab !== 401) fail(`退出后会话仍有效：${JSON.stringify(meAfter)}`)

    await page.reload({ waitUntil: 'networkidle2' })
    if (!(await page.evaluate(() => document.body.innerText)).includes('已退出登录')) fail('刷新后退出页丢失')

    // 主动重新登录必须再次出现密码页，不能凭旧 SSO 自动进入。
    await page.click('a.btn-primary')
    await page.waitForSelector('input[name=username]', { timeout: 20000 }).catch(() => fail('重新登录未出现密码页'))
    if (!(await login(page, user, { handoff, shot: false }))) return

    const adminUser = fixtures.users.find((item) => item.alias === 'admin')
    if (!adminUser?.lab_admin) fail('fixtures 缺少 Lab 管理员')
    const adminContext = await browser.createBrowserContext()
    const adminPage = await adminContext.newPage()
    await adminPage.setViewport({ width: 1200, height: 850 })
    if (!(await login(adminPage, adminUser, { shot: false, handoff }))) return
    const adminIds = await adminPage.evaluate(async () => {
      const lab = await fetch('/api/v2/lab/platform/me', { credentials: 'same-origin' }).then((r) => r.json())
      const coder = await fetch('/api/v2/users/me', { credentials: 'same-origin' }).then((r) => r.json())
      return { admin: lab.subject?.is_admin, coder: coder.id ?? coder.user_id, lab: lab.subject?.coder_user_id }
    })
    if (adminIds.coder !== adminUser.coder_user_id || adminIds.lab !== adminUser.coder_user_id) fail('管理员 Coder/Lab UUID 不一致')
    if (adminIds.admin !== true) fail('Lab 管理员标记未生效')
    const adminRead = await api(adminPage, 'GET', '/api/v2/lab/platform/admin/requests')
    if (adminRead.status !== 200) fail(`Lab 管理员 API 读取失败：${adminRead.status}`)
    await adminPage.goto(`${base}/lab/`, { waitUntil: 'networkidle2' })
    const adminMenu = await adminPage.$eval('a[href$="/admin/approvals"]', (node) => node.textContent).catch(() => null)
    if (!adminMenu || !/[\u4e00-\u9fff]/.test(adminMenu)) fail('管理员菜单缺失或非中文')
    if (!(await adminPage.$('.logout-button'))) fail('管理员页面缺少退出登录按钮')
    await adminPage.screenshot({ path: path.join(shots, '25-identity-admin.png') })
    await adminContext.close()
    console.log('identity-browser-check: PASS（匿名入口、member/admin OIDC、UUID、刷新、隔离、CSRF、internal、外部回跳）')
  } finally {
    await page.close()
    await context.close()
    await browser.disconnect()
  }
}

if (require.main === module) {
  main()
    .catch((error) => {
      console.error(`identity-browser-check: ERROR ${error.message}`)
      process.exitCode = 1
    })
    .finally(() => process.exit(process.exitCode ?? 0))
}

module.exports = { login }
