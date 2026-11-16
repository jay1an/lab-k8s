#!/usr/bin/env node
/*
 * R5 中文界面截图：桌面、390px、逐卡展开、降级/未知、工作区连接。
 * 依赖 integration/README.md 中的 CDP 预览方式；所有目标均为回环地址。
 */
const path = require('node:path')
const fs = require('node:fs/promises')
const puppeteer = require(process.env.PUPPETEER_MODULE || 'puppeteer-core')

const base = process.env.PORTAL_BASE || 'http://127.0.0.1:4185'
const cdp = process.env.CDP_URL || 'http://127.0.0.1:9222'
const outDir = path.resolve(process.env.OUT || 'screenshots')

const DESKTOP = { width: 1440, height: 1200 }
const PHONE = { width: 390, height: 844, isMobile: true, hasTouch: true, deviceScaleFactor: 1 }

async function settle(page) {
  await page.waitForNetworkIdle({ idleTime: 350, timeout: 15000 }).catch(() => {})
  await new Promise((resolve) => setTimeout(resolve, 250))
}

async function capture(browser, name, { url, viewport = DESKTOP, action }) {
  const page = await browser.newPage()
  try {
    await page.setViewport(viewport)
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 20000 })
    await settle(page)
    if (action) {
      await action(page)
      await settle(page)
    }
    const file = path.join(outDir, `${name}.png`)
    await page.screenshot({ path: file })
    console.log(`${name}: ${(await fs.stat(file)).size} bytes`)
  } finally {
    await page.close()
  }
}

async function expandNode(page, nodeName) {
  await page.evaluate((name) => {
    const card = [...document.querySelectorAll('.node-card')].find((item) => item.querySelector('h3')?.textContent === name)
    if (!card) throw new Error(`node not found: ${name}`)
    const button = [...card.querySelectorAll('button')].find((item) => item.textContent.includes('展开逐卡详情'))
    if (!button) throw new Error('expand button not found')
    button.click()
    card.scrollIntoView({ block: 'start' })
  }, nodeName)
}

async function openConnections(page, workspaceName) {
  await page.evaluate((name) => {
    const card = [...document.querySelectorAll('.workspace-card')].find((item) => item.querySelector('h3')?.textContent === name)
    if (!card) throw new Error(`workspace not found: ${name}`)
    const button = [...card.querySelectorAll('button')].find((item) => item.textContent.includes('查看连接方式'))
    if (!button) throw new Error('connections button not found')
    button.click()
  }, workspaceName)
  await page.waitForSelector('.connection-list', { timeout: 5000 })
}

async function main() {
  await fs.mkdir(outDir, { recursive: true })
  const browser = await puppeteer.connect({ browserURL: cdp, defaultViewport: null })
  const fixture = (page, persona = 'basic', scenario = 'fresh') =>
    `${base}/lab/${page}?mode=fixture&persona=${persona}&scenario=${scenario}`

  await capture(browser, '01-overview', { url: fixture('') })
  await capture(browser, '02-resources-summary', { url: fixture('resources') })
  await capture(browser, '03-resources-gpu', {
    url: fixture('resources'),
    action: (page) => expandNode(page, 'compute-demo-02'),
  })
  await capture(browser, '03b-resources-zero-allocated', {
    url: fixture('resources'),
    action: (page) => expandNode(page, 'compute-demo-01'),
  })
  await capture(browser, '04-resources-390', { url: fixture('resources'), viewport: PHONE })
  await capture(browser, '05-resources-degraded', { url: fixture('resources', 'basic', 'degraded') })
  await capture(browser, '06-resources-unknown', { url: fixture('resources', 'basic', 'unknown') })
  await capture(browser, '07-workspaces', { url: fixture('workspaces'), viewport: { width: 1440, height: 1100 } })
  await capture(browser, '08-workspace-connections', {
    url: fixture('workspaces'),
    viewport: { width: 1440, height: 1400 },
    action: (page) => openConnections(page, 'demo-training'),
  })
  await capture(browser, '09-workspace-stopped', {
    url: fixture('workspaces'),
    viewport: { width: 1440, height: 1200 },
    action: (page) => openConnections(page, 'demo-paused'),
  })
  await capture(browser, '10-workspace-unsafe', {
    url: fixture('workspaces', 'basic', 'unsafe'),
    viewport: { width: 1440, height: 1200 },
    action: (page) => openConnections(page, 'demo-training'),
  })
  await capture(browser, '11-admin-approvals', { url: fixture('admin/approvals', 'admin') })
  await capture(browser, '12-storage', { url: fixture('storage') })
  await capture(browser, '13-overview-390', { url: fixture(''), viewport: PHONE })
  await capture(browser, '14-workspace-connections-390', {
    url: fixture('workspaces'),
    viewport: { width: 390, height: 1200, isMobile: true, hasTouch: true, deviceScaleFactor: 1 },
    action: (page) => openConnections(page, 'demo-training'),
  })
  await capture(browser, '15-resources-expired', { url: fixture('resources', 'basic', 'expired') })
  await capture(browser, '16-resources-refresh-failed', {
    url: fixture('resources', 'basic', 'expired-failing'),
    action: async (page) => {
      await page.evaluate(() => {
        const button = [...document.querySelectorAll('button')].find((item) => item.textContent.trim() === '刷新')
        if (!button) throw new Error('refresh button not found')
        button.click()
      })
      await page.waitForFunction(() => document.body.textContent.includes('当前显示的是上次成功获取的数据'), { timeout: 5000 })
    },
  })
  await capture(browser, '17-workspaces-session-expired', {
    url: fixture('workspaces', 'basic', 'session'),
    action: async (page) => {
      await page.evaluate(() => {
        const button = [...document.querySelectorAll('button')].find((item) => item.textContent.includes('刷新'))
        if (!button) throw new Error('refresh button not found')
        button.click()
      })
      await page.waitForFunction(() => document.body.textContent.includes('会话已过期'), { timeout: 5000 })
    },
  })
  await capture(browser, '19-review-banner', {
    url: `${process.env.REVIEW_BASE || 'http://127.0.0.1:4189'}/lab/?mode=fixture&persona=basic`,
    viewport: { width: 1440, height: 1100 },
  })
  await capture(browser, '20-production-fixture-disabled', {
    url: `${process.env.PROD_BASE || 'http://127.0.0.1:4188'}/lab/?mode=fixture&persona=basic`,
    viewport: { width: 1440, height: 900 },
  })
  if (process.env.AUTH_BASE) {
    await capture(browser, '21-login-handoff', {
      url: `${process.env.AUTH_BASE}/lab/?mode=fixture`,
      viewport: { width: 1200, height: 800 },
    })
  }
  if (process.env.IDENTITY_BASE) {
    await capture(browser, '22-identity-entry', {
      url: `${process.env.IDENTITY_BASE}/lab/`,
      viewport: { width: 1200, height: 800 },
    })
  }
  await capture(browser, '18-workspaces-stopped-after-refresh', {
    url: fixture('workspaces', 'basic', 'stopped'),
    viewport: { width: 1440, height: 1200 },
    action: async (page) => {
      await page.waitForSelector('.workspace-card')
      await openConnections(page, 'demo-training')
      await page.evaluate(() => {
        const button = [...document.querySelectorAll('button')].find((item) => item.textContent.trim() === '刷新')
        if (!button) throw new Error('refresh button not found')
        button.click()
      })
      await page.waitForFunction(
        () => {
          const badges = document.querySelector('.workspace-card .workspace-badges')
          return badges?.textContent?.includes('已停止')
        },
        { timeout: 5000 },
      )
    },
  })

  await browser.disconnect()
  console.log('capture complete')
}

main().catch((error) => {
  console.error(error)
  process.exit(1)
})
