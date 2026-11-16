#!/usr/bin/env node
// 退出失败路径的真实浏览器故障注入：Coder logout 500、IdP discovery 不可达。
// 只改本次浏览器请求的响应，不修改后端；登录仍走真实 OIDC。
const fs = require('node:fs')
const path = require('node:path')
const puppeteer = require(process.env.PUPPETEER_MODULE || 'puppeteer-core')

const base = process.env.IDENTITY_BASE || 'http://127.0.0.1:4302'
const handoffPath = process.env.HANDOFF
const fixturesPath = process.env.FIXTURES
const shots = path.resolve(process.env.OUT || 'target/review-round8/failure-out')
let failures = 0
const check = (name, ok) => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}`)
  if (!ok) failures += 1
}

async function login(page, user) {
  await page.goto(`${base}/lab/`, { waitUntil: 'networkidle2' })
  await page.click('a.btn-primary')
  await page.waitForSelector('input[name=username]', { timeout: 20000 })
  await page.type('input[name=username]', user.username)
  await page.type('input[name=password]', user.password)
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle2', timeout: 30000 }).catch(() => {}),
    page.evaluate(() => document.querySelector('input[type=submit],button[type=submit]').click()),
  ])
  await new Promise((resolve) => setTimeout(resolve, 1200))
}

async function main() {
  fs.mkdirSync(shots, { recursive: true })
  if (!handoffPath || !fixturesPath) throw new Error('set HANDOFF and FIXTURES')
  const fixtures = JSON.parse(fs.readFileSync(fixturesPath, 'utf8'))
  const user = fixtures.users.find((item) => item.alias === 'member')
  const browser = await puppeteer.connect({ browserURL: process.env.CDP_URL || 'http://127.0.0.1:9222' })

  // 1) Coder logout 500：应隐藏旧视图并说明 Coder 步骤未完成。
  const context1 = await browser.createBrowserContext()
  const page1 = await context1.newPage()
  await login(page1, user)
  await page1.setRequestInterception(true)
  page1.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/v2/users/logout')) {
      request.respond({ status: 500, contentType: 'application/json', body: '{"message":"injected"}' })
    } else request.continue()
  })
  await page1.evaluate(() => document.querySelector('.logout-button').click())
  await page1.waitForFunction(() => document.body.innerText.includes('退出未完成'), { timeout: 10000 }).catch(() => {})
  const text1 = await page1.evaluate(() => document.body.innerText)
  check('Coder 500 显示退出未完成', text1.includes('退出未完成') && text1.includes('Coder'))
  check('Coder 500 隐藏旧敏感视图', !text1.includes('集群资源') && !text1.includes('连接服务'))
  await page1.screenshot({ path: path.join(shots, 'logout-coder-500.png') })
  await context1.close()

  // 2) IdP discovery 不可达：Coder 已退出但 IdP 步骤失败，不显示完整成功。
  const context2 = await browser.createBrowserContext()
  const page2 = await context2.newPage()
  await login(page2, user)
  await page2.setRequestInterception(true)
  page2.on('request', (request) => {
    if (request.url().includes('/.well-known/openid-configuration')) request.abort('failed')
    else request.continue()
  })
  await page2.evaluate(() => document.querySelector('.logout-button').click())
  await page2.waitForFunction(() => document.body.innerText.includes('退出未完成'), { timeout: 10000 }).catch(() => {})
  const text2 = await page2.evaluate(() => document.body.innerText)
  check('IdP 不可达显示退出未完成', text2.includes('退出未完成'))
  check('IdP 不可达明确 Coder 已退出/IdP 可能仍有效', /身份服务不可达|IdP 登录可能仍有效/.test(text2))
  await page2.screenshot({ path: path.join(shots, 'logout-idp-unreachable.png') })
  await context2.close()
  await browser.disconnect()
}

main()
  .catch((error) => {
    console.error(`identity-logout-failure-check: ERROR ${error.message}`)
    process.exitCode = 1
  })
  .finally(() => process.exit(failures ? 1 : process.exitCode ?? 0))
