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
const shots = path.resolve(process.env.OUT || 'screenshots')
const userAlias = process.env.IDENTITY_USER || 'member'

function fail(message) {
  console.error(`identity-browser-check: FAIL ${message}`)
  process.exitCode = 1
}
function blocked(message) {
  console.error(`identity-browser-check: BLOCKED ${message}`)
  process.exitCode = 2
}

async function login(page, user) {
  await page.goto(`${base}/lab/resources`, { waitUntil: 'networkidle2', timeout: 30000 })
  const entry = await page.evaluate(() => ({
    heading: document.querySelector('h1')?.textContent?.trim() ?? '',
    banner: document.querySelector('.preview-banner')?.textContent ?? '',
    href: document.querySelector('a.btn-primary')?.getAttribute('href') ?? '',
  }))
  if (entry.heading !== '需要登录') fail(`匿名入口标题异常：${entry.heading}`)
  if (!entry.banner.includes('回环身份候选')) fail('缺少身份候选横幅')
  if (!entry.href.includes('/login?redirect=')) fail(`登录链接异常：${entry.href}`)
  await page.screenshot({ path: path.join(shots, '22-identity-entry.png') })

  await page.click('a.btn-primary')
  await page.waitForSelector('a,button', { timeout: 20000 })
  await page.evaluate(() => {
    const button = [...document.querySelectorAll('a,button')].find((item) => /OpenID Connect/i.test(item.innerText))
    if (!button) throw new Error('找不到 OpenID Connect 入口')
    button.click()
  })
  await page.waitForSelector('input[name=username]', { timeout: 20000 })
  await page.type('input[name=username]', user.username, { delay: 15 })
  await page.type('input[name=password]', user.password, { delay: 15 })
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle2', timeout: 30000 }).catch(() => {}),
    page.evaluate(() => document.querySelector('input[type=submit],button[type=submit]').click()),
  ])
  await new Promise((resolve) => setTimeout(resolve, 2000))
  const body = await page.evaluate(() => document.body.innerText)
  if (/Incorrect login type/i.test(body)) {
    await page.screenshot({ path: path.join(shots, '23-identity-oidc-blocked.png') })
    blocked('Coder OIDC 回调拒绝：合成用户 login type 是 password，不是 oidc（W2 后端阻塞）')
    return false
  }
  return true
}

async function main() {
  if (!handoffPath || !fixturesPath) {
    console.error('set HANDOFF and FIXTURES (absolute paths)')
    process.exit(2)
  }
  const handoff = JSON.parse(fs.readFileSync(handoffPath, 'utf8'))
  const fixtures = JSON.parse(fs.readFileSync(fixturesPath, 'utf8'))
  if (fixtures.candidate_id !== handoff.candidate_id) fail('fixtures 与 handoff candidate_id 不一致')
  const user = fixtures.users.find((item) => item.alias === userAlias)
  if (!user) fail(`fixtures 缺少 ${userAlias}`)
  if (new URL(base).port !== new URL(handoff.public_origin).port) fail('IDENTITY_BASE 与 handoff public_origin 不一致')

  const browser = await puppeteer.connect({ browserURL: cdp })
  const context = await browser.createBrowserContext()
  const page = await context.newPage()
  await page.setViewport({ width: 1200, height: 850 })
  try {
    const loggedIn = await login(page, user)
    if (!loggedIn) return
    if (!page.url().startsWith(`${base}/lab/`)) fail(`登录后未回到 Lab：${new URL(page.url()).pathname}`)
    await page.screenshot({ path: path.join(shots, '24-identity-success.png') })

    const ids = await page.evaluate(async () => {
      const headers = { Accept: 'application/json' }
      const coder = await fetch('/api/v2/users/me', { headers, credentials: 'same-origin' }).then((r) => r.json())
      const lab = await fetch('/api/v2/lab/platform/me', { headers, credentials: 'same-origin' }).then((r) => r.json())
      return { coder: coder.id ?? coder.user_id, lab: lab.subject?.coder_user_id, csrf: lab.csrf_token }
    })
    if (ids.coder !== user.coder_user_id || ids.lab !== user.coder_user_id) {
      fail(`Coder/Lab UUID 不一致：coder=${ids.coder} lab=${ids.lab}`)
    }
    await page.reload({ waitUntil: 'networkidle2' })
    if (!(await page.evaluate(() => document.body.innerText)).includes('总览')) fail('刷新后身份未保持')
    if (!ids.csrf) fail('Lab /me 未返回 CSRF token')

    const other = await browser.createBrowserContext()
    const otherPage = await other.newPage()
    await otherPage.goto(`${base}/lab/`, { waitUntil: 'networkidle2' })
    if (!(await otherPage.evaluate(() => document.body.innerText)).includes('需要登录')) fail('第二个浏览器身份串号')
    await other.close()
    console.log('identity-browser-check: PASS（匿名入口、OIDC 登录、UUID、刷新、浏览器隔离）')
  } finally {
    await page.close()
    await context.close()
    await browser.disconnect()
  }
}

main()
  .catch((error) => {
    console.error(`identity-browser-check: ERROR ${error.message}`)
    process.exitCode = 1
  })
  .finally(() => process.exit(process.exitCode ?? 0))
