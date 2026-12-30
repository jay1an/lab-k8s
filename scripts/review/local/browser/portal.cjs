// Exercise the production bundle with synthetic API responses only. Chromium
// has no resolver or proxy and every unrecognised request is a test failure.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { checkChinese } = require('./launch.cjs')
const origin = 'https://coder.lab.apple1ab.site'
const platform = '/api/v2/lab/platform'

function fixture(name) {
  return JSON.parse(fs.readFileSync('web/lab-portal/src/fixtures/' + name + '.json', 'utf8'))
}

async function portalPage(browser, { dist, out, width, scheme, respond }) {
  const context = await browser.newContext({
    reducedMotion: 'reduce', serviceWorkers: 'block', locale: 'zh-CN', timezoneId: 'Asia/Shanghai',
    colorScheme: scheme, viewport: { width, height: width < 600 ? 800 : 920 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(5500)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await context.route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    const file = url.pathname
    try {
      if (url.origin === origin && request.method() === 'GET') {
        if (request.resourceType() === 'document' && file.startsWith('/lab/')) {
          return route.fulfill({ path: path.join(dist, 'index.html') })
        }
        if (/^\/lab\/assets\/[\w-]+\.(css|js|svg|woff2)$/.test(file)) {
          return route.fulfill({ path: path.join(dist, file.slice(5)) })
        }
      }
      if (url.origin === origin && file.startsWith('/api/v2/')) {
        const key = file.startsWith(platform + '/') ? file.slice(platform.length) : file
        const result = await respond(request.method(), key, request, url.searchParams)
        if (result) return route.fulfill(result)
        if (key === '/me/gpu-credits' && request.method() === 'GET') {
          return route.fulfill({ json: require('./credits.cjs').credits() })
        }
      }
      errors.push(request.method() + ' ' + file)
    } catch (err) {
      errors.push(String(err))
    }
    return route.abort()
  })
  const open = route => page.goto(origin + '/lab' + route, { waitUntil: 'domcontentloaded' })
  const capture = async name => {
    assert.deepEqual(errors, [])
    await checkChinese(page)
    const excess = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    assert.ok(excess <= 1, name + ' horizontal overflow: ' + excess)
    await page.screenshot({ path: path.join(out, name + '-' + width + '-' + scheme + '.png'),
      fullPage: true, animations: 'disabled' })
  }
  async function close() {
    await context.close()
    assert.deepEqual(errors, [])
  }
  return { page, open, capture, close, errors }
}

module.exports = { portalPage, fixture }
