// Two real tabs in one isolated browser profile. No Coder session, password,
// server, or external identity provider is involved.
const assert = require('node:assert/strict')
const { launchPreview } = require('./launch.cjs')
const { portalPage } = require('./portal.cjs')
const { setup } = require('./student.cjs')
const [dist, out] = process.argv.slice(2)

async function verify(browser) {
  const student = setup()
  const permit = Promise.withResolvers()
  let signedIn = true,
    posts = 0,
    configs = 0
  async function respond(method, path) {
    if (path === '/me' && !signedIn) {
      await permit.promise
      return { status: 401, json: { code: 'UNAUTHENTICATED', message: 'signed out' } }
    }
    return student.respond(method, path)
  }
  const { page, open, close, capture, errors } = await portalPage(browser, {
    dist,
    out,
    width: 1360,
    scheme: 'light',
    respond,
  })
  const context = page.context()
  const origin = 'https://coder.lab.apple1ab.site'
  const issuer = 'https://idp.lab.apple1ab.site/realms/lab-candidate'
  const post = origin + '/lab/signed-out'
  const end = issuer + '/protocol/openid-connect/logout'
  const second = await context.newPage()
  second.on('pageerror', (e) => errors.push(e.message))
  second.setDefaultTimeout(5000)
  await second.setViewportSize({ width: 390, height: 800 })
  await context.route('**/*', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.origin + url.pathname
    try {
      if (path === origin + '/') {
        assert.equal(req.method(), 'GET')
        return route.fulfill({
          contentType: 'text/html',
          body: '<meta property="csrf-token" content="test-session">',
        })
      }
      if (path === origin + '/api/v2/users/logout') {
        assert.equal(req.method(), 'POST')
        assert.equal(req.headers()['x-csrf-token'], 'test-session')
        signedIn = false
        posts++
        return route.fulfill({ status: 200, json: {} })
      }
      if (path === origin + '/lab/identity-config.json') {
        if (++configs === 1) return route.fulfill({ status: 503, json: {} })
        return route.fulfill({
          json: {
            schema_version: 'lab.identity-runtime.v1',
            issuer,
            client_id: 'coder',
            end_session_endpoint: end,
            post_logout_redirect_uri: post,
          },
        })
      }
      if (path === issuer + '/.well-known/openid-configuration') return route.fulfill({ json: { issuer } })
      if (path === end) {
        assert.equal(url.searchParams.get('client_id'), 'coder')
        assert.equal(url.searchParams.get('post_logout_redirect_uri'), post)
        const state = url.searchParams.get('state')
        assert.match(state, /^[a-f0-9-]{36}$/)
        const returnURL = post + '?state=' + state
        return route.fulfill({
          contentType: 'text/html',
          body: '<script>location.replace(' + JSON.stringify(returnURL) + ')</script>',
        })
      }
      return route.fallback()
    } catch (e) {
      errors.push(String(e))
      return route.abort()
    }
  })
  try {
    await open('/training')
    await second.goto(page.url(), { waitUntil: 'domcontentloaded' })
    for (const tab of [page, second]) await tab.locator('.task-entry').first().waitFor()
    await page.getByRole('button', { name: '退出登录' }).click()
    await page.getByRole('button', { name: '重试退出' }).waitFor()
    await second.getByText('会话已过期').waitFor()
    for (const tab of [page, second]) {
      assert.equal(await tab.locator('.task-entry').count(), 0)
      assert.ok(!(await tab.getByText(student.me.subject.display_name).count()))
    }
    await capture('logout-retry')
    await page.getByRole('button', { name: '重试退出' }).click()
    await page.waitForURL(post + '?**')
    await page.getByText('正在确认登录状态…').waitFor()
    const marker = () => page.evaluate(() => sessionStorage.getItem('lab-portal.logout'))
    assert.equal(await marker(), 'pending')
    permit.resolve()
    await page.getByRole('heading', { name: '已退出登录' }).waitFor()
    await page.waitForFunction(() => sessionStorage.getItem('lab-portal.logout') === 'complete')
    assert.equal(posts, 1)
    assert.equal(configs, 2)
    assert.ok(await second.getByText('会话已过期').isVisible())
    await capture('logout-complete')
    console.log(
      'PASS two tabs cleared, config retry, Coder ended once, matching callback and signed-out confirmation',
    )
  } finally {
    permit.resolve()
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    await verify(browser)
  } finally {
    await browser.close()
  }
}
main().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
