#!/usr/bin/env node
// 退出失败路径的真实浏览器故障注入：Coder logout 500、IdP discovery 不可达。
// 只改本次浏览器请求的响应，不修改后端；登录复用已严格校验的 browser helper。
const fs = require('node:fs')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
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
function privateRead(file) {
  if (!path.isAbsolute(file)) throw new Error('handoff/fixtures 必须是绝对路径')
  const dir = fs.statSync(path.dirname(file))
  const stat = fs.statSync(file)
  if ((dir.mode & 0o777) !== 0o700 || (stat.mode & 0o777) !== 0o600) throw new Error('handoff/fixtures 权限必须是 0700/0600')
  return JSON.parse(fs.readFileSync(file, 'utf8'))
}

async function main() {
  fs.mkdirSync(shots, { recursive: true })
  if (!handoffPath || !fixturesPath) throw new Error('set HANDOFF and FIXTURES')
  const { readHandoffFile } = await import(pathToFileURL(path.join(__dirname, 'identity-preview.mjs')).href)
  const handoff = readHandoffFile(handoffPath)
  const fixtures = privateRead(fixturesPath)
  if (fixtures.candidate_id !== handoff.candidate_id) throw new Error('fixtures candidate_id 不一致')
  if (new URL(base).origin !== new URL(handoff.public_origin).origin) throw new Error('IDENTITY_BASE 与 handoff origin 不一致')
  process.env.IDENTITY_BASE = base
  process.env.HANDOFF = handoffPath
  process.env.FIXTURES = fixturesPath
  const { login } = require('./identity-browser-check.cjs')
  const user = fixtures.users.find((item) => item.alias === 'member')
  if (!user) throw new Error('fixtures 缺少 member')
  const browser = await puppeteer.connect({ browserURL: process.env.CDP_URL || 'http://127.0.0.1:9222' })

  // 1) Coder logout 500：应隐藏旧视图并说明 Coder 步骤未完成。
  const context1 = await browser.createBrowserContext()
  const page1 = await context1.newPage()
  await login(page1, user, { handoff, shot: false })
  await page1.setRequestInterception(true)
  page1.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/v2/users/logout')) {
      request.respond({ status: 500, contentType: 'application/json', body: '{"message":"injected"}' })
    } else request.continue()
  })
  await page1.evaluate(() => document.querySelector('.logout-button').click())
  await page1.waitForFunction(() => document.body.innerText.includes('退出未完成'), { timeout: 10000 })
  const text1 = await page1.evaluate(() => document.body.innerText)
  check('Coder 500 显示退出未完成', text1.includes('退出未完成') && text1.includes('Coder'))
  check('Coder 500 隐藏旧敏感视图', !text1.includes('集群资源') && !text1.includes('连接服务'))
  await page1.screenshot({ path: path.join(shots, 'logout-coder-500.png') })
  await context1.close()

  // 2) IdP discovery 不可达：Coder 已退出但 IdP 步骤失败，不显示完整成功。
  const context2 = await browser.createBrowserContext()
  const page2 = await context2.newPage()
  await login(page2, user, { handoff, shot: false })
  await page2.setRequestInterception(true)
  page2.on('request', (request) => {
    if (request.url().includes('/.well-known/openid-configuration')) request.abort('failed')
    else request.continue()
  })
  await page2.evaluate(() => document.querySelector('.logout-button').click())
  await page2.waitForFunction(() => document.body.innerText.includes('退出未完成'), { timeout: 10000 })
  const text2 = await page2.evaluate(() => document.body.innerText)
  check('IdP 不可达显示退出未完成', text2.includes('退出未完成'))
  check('IdP 不可达明确 IdP 可能仍有效', /身份服务不可达|IdP 登录可能仍有效/.test(text2))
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
