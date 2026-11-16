#!/usr/bin/env node
const path = require('node:path')
const puppeteer = require(process.env.PUPPETEER_MODULE || 'puppeteer-core')
const cdp = process.env.CDP_URL || 'http://127.0.0.1:9222'
const url = (process.env.IDENTITY_BASE || 'http://127.0.0.1:4290') + '/lab/'
const out = path.resolve(process.env.OUT || 'screenshots', '22-identity-entry.png')

;(async () => {
  const browser = await puppeteer.connect({ browserURL: cdp })
  const page = await browser.newPage()
  try {
    await page.setViewport({ width: 1200, height: 800 })
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 20000 })
    await page.waitForNetworkIdle({ idleTime: 350, timeout: 10000 }).catch(() => {})
    const heading = await page.$eval('h1', (node) => node.textContent).catch(() => '')
    const banner = await page.$eval('.preview-banner', (node) => node.textContent).catch(() => '')
    console.log(`heading=${heading.trim()} banner=${banner.includes('回环身份候选')}`)
    await page.screenshot({ path: out })
    console.log(`wrote ${out}`)
  } finally {
    await page.close()
    await browser.disconnect()
  }
})().catch((error) => {
  console.error(error.message)
  process.exit(1)
})
