#!/usr/bin/env node
/*
 * Reproducible screenshot capture over the Chrome DevTools Protocol.
 *
 * It drives headless Chromium with a real 390px viewport (the command-line
 * screenshot mode clamps to ~492px) and can click through the UI, which the
 * static screenshot mode cannot.
 *
 * Usage (see integration/README.md):
 *   PUPPETEER_MODULE=/tmp/w4capture/node_modules/puppeteer-core \
 *   CDP_URL=http://127.0.0.1:9222 \
 *   PORTAL_BASE=http://127.0.0.1:4180 \
 *   DEAD_BASE=http://127.0.0.1:4181 \
 *   node integration/capture.cjs
 *
 * The browser runs on the workstation; the script runs on lab-control-01 and
 * reaches it through an SSH reverse tunnel. All targets are loopback.
 */
const path = require('node:path')
const fs = require('node:fs/promises')
const puppeteer = require(process.env.PUPPETEER_MODULE || 'puppeteer-core')

const base = process.env.PORTAL_BASE || 'http://127.0.0.1:4180'
const deadBase = process.env.DEAD_BASE || 'http://127.0.0.1:4181'
const cdp = process.env.CDP_URL || 'http://127.0.0.1:9222'
const outDir = path.resolve(process.env.OUT || 'screenshots')

const DESKTOP = { width: 1440, height: 1150 }
const PHONE = { width: 390, height: 844, isMobile: true, hasTouch: true, deviceScaleFactor: 1 }

async function settle(page) {
  await page.waitForNetworkIdle({ idleTime: 350, timeout: 15000 }).catch(() => {})
  // Let fonts and the last React paint settle.
  await new Promise((resolve) => setTimeout(resolve, 250))
}

async function capture(browser, name, { url, viewport = DESKTOP, action, fullPage = false }) {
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
    await page.screenshot({ path: file, fullPage })
    const size = (await fs.stat(file)).size
    console.log(`${name}: ${size} bytes (${viewport.width}x${viewport.height})`)
  } finally {
    await page.close()
  }
}

async function clickEnabledReview(page) {
  await page.evaluate(() => {
    const button = [...document.querySelectorAll('button')].find(
      (candidate) => candidate.textContent.trim() === 'Review' && !candidate.disabled,
    )
    if (!button) throw new Error('no enabled Review button')
    button.click()
  })
  await page.waitForSelector('[role="dialog"]', { timeout: 5000 })
}

async function main() {
  await fs.mkdir(outDir, { recursive: true })
  const browser = await puppeteer.connect({ browserURL: cdp, defaultViewport: null })

  // ---- fixture preview ----
  const fixture = (persona) => `${base}/lab/?mode=fixture&persona=${persona}`

  await capture(browser, '01-overview-basic', { url: fixture('basic') })
  await capture(browser, '02-overview-onboarding', { url: fixture('onboarding'), viewport: { width: 1440, height: 1250 } })
  await capture(browser, '03-overview-narrow', { url: fixture('gpu'), viewport: PHONE })
  await capture(browser, '04-requests-list', { url: `${base}/lab/requests?mode=fixture&persona=basic`, viewport: { width: 1440, height: 1000 } })
  await capture(browser, '05-request-new', { url: `${base}/lab/requests/new?mode=fixture&persona=basic`, viewport: { width: 1440, height: 1400 } })
  await capture(browser, '06-request-detail', {
    url: `${base}/lab/requests?mode=fixture&persona=basic`,
    viewport: { width: 1440, height: 1000 },
    action: async (page) => {
      const href = await page.$eval('.data-table a[href*="/requests/"]', (anchor) => anchor.getAttribute('href'))
      await page.goto(`${base}${href}`, { waitUntil: 'domcontentloaded' })
    },
  })
  await capture(browser, '07-grants', { url: `${base}/lab/grants?mode=fixture&persona=basic`, viewport: { width: 1440, height: 1000 } })
  await capture(browser, '08-storage', { url: `${base}/lab/storage?mode=fixture&persona=onboarding`, viewport: { width: 1440, height: 1300 } })
  await capture(browser, '09-admin-approvals', { url: `${base}/lab/admin/approvals?mode=fixture&persona=admin`, viewport: { width: 1440, height: 1200 } })
  await capture(browser, '10-admin-users', { url: `${base}/lab/admin/users?mode=fixture&persona=admin`, viewport: { width: 1440, height: 1050 } })
  await capture(browser, '11-admin-user-home-failed', {
    url: `${base}/lab/admin/users?mode=fixture&persona=admin`,
    viewport: { width: 1440, height: 1450 },
    action: async (page) => {
      await page.evaluate(() => {
        const link = [...document.querySelectorAll('a')].find((anchor) => anchor.textContent.includes('Ravi Kumar'))
        if (!link) throw new Error('Ravi Kumar link not found')
        link.click()
      })
      await page.waitForFunction(() => location.pathname.startsWith('/lab/admin/users/'))
      await page.waitForNetworkIdle({ idleTime: 300, timeout: 10000 }).catch(() => {})
    },
  })
  await capture(browser, '12-admin-audit', { url: `${base}/lab/admin/audit?mode=fixture&persona=admin`, viewport: { width: 1500, height: 1050 } })
  await capture(browser, '13-api-unavailable', { url: `${deadBase}/lab/?mode=live`, viewport: { width: 1200, height: 800 } })

  // ---- live Lab API (same-origin proxy, real service) ----
  await capture(browser, '14-live-overview', {
    url: `${base}/lab/?token=member&mode=live`,
  })
  await capture(browser, '15-live-requests', {
    url: `${base}/lab/?token=member&mode=live`,
    viewport: { width: 1440, height: 1050 },
    action: async (page) => {
      await page.goto(`${base}/lab/requests`, { waitUntil: 'domcontentloaded' })
    },
  })
  await capture(browser, '16-live-grants', {
    url: `${base}/lab/?token=member&mode=live`,
    viewport: { width: 1440, height: 1000 },
    action: async (page) => {
      await page.goto(`${base}/lab/grants`, { waitUntil: 'domcontentloaded' })
    },
  })
  await capture(browser, '17-live-approvals', {
    url: `${base}/lab/?token=admin&mode=live`,
    viewport: { width: 1440, height: 1250 },
    action: async (page) => {
      await page.goto(`${base}/lab/admin/approvals`, { waitUntil: 'domcontentloaded' })
    },
  })
  await capture(browser, '18-live-approve-dialog', {
    url: `${base}/lab/?token=admin&mode=live`,
    viewport: { width: 1440, height: 1250 },
    action: async (page) => {
      await page.goto(`${base}/lab/admin/approvals`, { waitUntil: 'domcontentloaded' })
      await page.waitForSelector('.queue-item')
      await clickEnabledReview(page)
    },
  })
  await capture(browser, '19-live-storage', {
    url: `${base}/lab/?token=member&mode=live`,
    viewport: { width: 1440, height: 1300 },
    action: async (page) => {
      await page.goto(`${base}/lab/storage`, { waitUntil: 'domcontentloaded' })
    },
  })
  await capture(browser, '20-live-390-overview', { url: `${base}/lab/?token=member&mode=live`, viewport: PHONE })
  await capture(browser, '21-live-390-approve-dialog', {
    url: `${base}/lab/?token=admin&mode=live`,
    viewport: PHONE,
    action: async (page) => {
      await page.goto(`${base}/lab/admin/approvals`, { waitUntil: 'domcontentloaded' })
      await page.waitForSelector('.queue-item')
      await clickEnabledReview(page)
    },
  })

  await browser.disconnect()
  console.log('capture complete')
}

main().catch((error) => {
  console.error(error)
  process.exit(1)
})
