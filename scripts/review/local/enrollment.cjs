// The HTTP services are real. Only their upstream identities and compute
// nodes are fixtures. No component in this preview may reach a cluster.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const deps = require('node:module').createRequire(path.resolve(
  process.env.LAB_BROWSER_DEPS || 'target/sso-browser.VJsZ5H3b', 'package.json'))
const { chromium } = deps('playwright-core')
const chrome = deps('@sparticuz/chromium')
const [origin, folder] = process.argv.slice(2)
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)

async function open(browser, name, width) {
  const page = await browser.newPage({ locale: 'zh-CN', serviceWorkers: 'block',
    reducedMotion: 'reduce', viewport: { width, height: 900 } })
  page.setDefaultTimeout(8000)
  await page.route('**/*', route => new URL(route.request().url()).origin === origin
    ? route.continue() : route.abort())
  await page.goto(origin + '/lab/?token=' + name)
  await page.locator('main h1').first().waitFor()
  return page
}

async function inspect(page, name) {
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  await page.screenshot({ path: path.join(folder, name + '.png'), fullPage: true })
}

async function run(browser) {
  const student = await open(browser, 'member', 390)
  await student.getByRole('heading', { name: '等待管理员开通开发环境' }).waitFor()
  await inspect(student, 'first-visit')
  const admin = await open(browser, 'admin', 1360)
  await admin.getByRole('link', { name: '用户与额度' }).click()
  const alice = admin.locator('main a[href*="/admin/users/"]').filter({ hasText: 'alice' })
  await alice.first().click()
  await admin.getByRole('radio', { name: /日常科研/ }).check()
  await admin.getByRole('button', { name: '开通开发环境' }).click()
  const modal = admin.getByRole('dialog')
  assert.match(await modal.innerText(), /@alice/)
  await inspect(admin, 'confirm')
  const post = admin.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/onboarding'))
  await modal.getByRole('button', { name: '确认开通' }).click()
  const result = await post
  assert.deepEqual(result.request().postDataJSON(), { username: 'alice', profile: 'research' })
  assert.equal(result.status(), 202)
  await admin.locator('[aria-current=step]').filter({ hasText: '配置工作区' }).waitFor()
  await inspect(admin, 'accepted')
  await student.bringToFront()
  // The status must advance without a click on "刷新状态".
  await student.getByRole('heading', { name: '正在准备个人盘' }).waitFor({ timeout: 70_000 })
  // No Runtime is attached here. Never issue a synthetic ready receipt.
  assert.equal(await student.getByRole('link', { name: '新建工作区' }).count(), 0)
  await inspect(student, 'provisioning')
  console.log('PASS Chromium member, admin, real enrollment HTTP 202, pending Home state')
}

async function main() {
  const fonts = path.resolve('target/review-fonts')
  const env = { ...process.env }
  if (fs.existsSync(path.join(fonts, 'fonts.conf'))) env.FONTCONFIG_PATH = fonts
  const browser = await chromium.launch({ executablePath: await chrome.executablePath(), env,
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1',
      ...chrome.args.filter(a => !/single-process|insecure|disable-web-security|ignore-certificate/.test(a))] })
  try {
    await run(browser)
  } catch (error) {
    for (const [index, context] of browser.contexts().entries()) {
      const page = context.pages()[0]
      if (page) await inspect(page, 'failure-' + index).catch(() => {})
    }
    throw error
  } finally {
    await browser.close()
  }
}

main().catch(error => { console.error(error); process.exitCode = 1 })
