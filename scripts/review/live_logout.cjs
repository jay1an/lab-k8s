// Manual release check. Two fresh browser profiles for the same approved QA user.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const { chromium, chrome } = require('./local/browser/launch.cjs').browserTools()
const { owner, uid, sessions } = JSON.parse(fs.readFileSync(0, 'utf8'))
const origin = 'https://coder.lab.apple1ab.site'
const cloud = 'https://cloud.lab.apple1ab.site'
const idp = 'https://idp.lab.apple1ab.site'
const issuer = idp + '/realms/lab-candidate'
const logout = issuer + '/protocol/openid-connect/logout'
const lab = origin + '/lab/'
const api = origin + '/api/v2/lab/platform/me'
const posts = new Set([origin + '/api/v2/users/logout', logout + '/logout-confirm'])
let stage = 'browser'

async function openSession(browser, cookies) {
  stage = 'validate two portal tabs'
  const ctx = await browser.newContext({ serviceWorkers: 'block', locale: 'zh-CN', reducedMotion: 'reduce' })
  ctx.setDefaultTimeout(12500)
  await ctx.addCookies(cookies)
  await ctx.route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (![origin, cloud, idp].includes(url.origin)) return route.abort()
    if (['GET', 'HEAD', 'OPTIONS'].includes(request.method())) return route.continue()
    if (request.method() === 'POST' && posts.has(url.origin + url.pathname)) return route.continue()
    return route.abort()
  })
  const home = await ctx.newPage()
  const second = await ctx.newPage()
  for (const tab of [home, second]) {
    const response = tab.waitForResponse((r) => r.url() === api)
    await tab.goto(lab, { waitUntil: 'domcontentloaded' })
    const me = await (await response).json()
    assert.equal(me.subject.coder_user_id, owner)
    assert.equal(me.subject.is_admin, false)
    await tab.locator('main .desk-grid').waitFor()
  }
  stage = 'single sign-on to Cloud'
  const files = await ctx.newPage()
  await files.goto(cloud + '/apps/user_oidc/login/1', { waitUntil: 'domcontentloaded' })
  await files.waitForURL(cloud + '/**', { waitUntil: 'domcontentloaded' })
  const session = { ctx, home, second }
  await expectStatus(session, 200)
  return session
}

async function expectStatus({ ctx }, expected) {
  const results = await Promise.all([
    ctx.request.get(api, { maxRedirects: 0 }),
    ctx.request.get(origin + '/api/v2/users/me', { maxRedirects: 0 }),
    ctx.request.get(cloud + '/ocs/v2.php/cloud/user?format=json', {
      headers: { 'OCS-APIRequest': 'true', Accept: 'application/json' },
      maxRedirects: 0,
    }),
  ])
  const status = results.map((response) => response.status())
  console.log('Portal, Coder, Cloud', status.join(' '))
  assert.deepEqual(status, [expected, expected, expected])
  if (expected === 200) {
    assert.equal((await results[0].json()).subject.coder_user_id, owner)
    assert.equal((await results[1].json()).id, owner)
    assert.equal((await results[2].json()).ocs.data.id, uid)
  }
}

async function signOut(session) {
  stage = 'end Coder session and clear the other tab'
  const { home, second } = session
  await home.getByRole('button', { name: '退出登录' }).click()
  await second.getByText('会话已过期').waitFor()
  assert.equal(await second.locator('main .desk-grid').count(), 0)
  stage = 'confirm sign-out'
  await home.waitForURL((u) => u.origin === idp || u.pathname === '/lab/signed-out', {
    waitUntil: 'domcontentloaded',
  })
  if (home.url().startsWith(logout)) {
    const button = home.locator('#kc-logout')
    const action = await button.evaluate((element) => {
      const url = new URL(element.form.action)
      return url.origin + url.pathname
    })
    assert.equal(action, logout + '/logout-confirm')
    await button.click()
  }
  await home.waitForURL(lab + 'signed-out?**')
  await home.getByRole('heading', { name: '已退出登录' }).waitFor()
  stage = 'reject further requests on the signed-out session'
  await expectStatus(session, 401)
  stage = 'Keycloak requires another sign-in'
  await second.goto(origin + '/api/v2/users/oidc/callback?redirect=%2Flab%2F', {
    waitUntil: 'domcontentloaded',
  })
  assert.ok(second.url().startsWith(issuer + '/'))
  await second.locator('input[type="password"]').waitFor()
}

async function main() {
  const browser = await chromium.launch({
    executablePath: await chrome.executablePath(),
    env: Object.fromEntries(Object.entries(process.env).filter(([k]) => !/(all|https?)_proxy$/i.test(k))),
    args: [
      '--disable-http2',
      '--no-proxy-server',
      '--disable-quic',
      ...chrome.args.filter((a) => !/single-process|insecure|disable-web-security|ignore-certificate/.test(a)),
    ],
  })
  try {
    const first = await openSession(browser, sessions[0])
    const other = await openSession(browser, sessions[1])
    await signOut(first)
    stage = 'independent session remains active'
    await expectStatus(other, 200)
    await signOut(other)
    console.log('PASS both QA sessions signed out independently, no silent sign-in')
  } finally {
    await browser.close()
  }
}

main().catch((error) => {
  console.log('FAILED', stage, error.name)
  process.exitCode = 1
})
