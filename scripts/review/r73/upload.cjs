// Only grant the standard Cloud Files page one write target, the QA fixture.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const { chromium, chrome } = require('../local/browser/launch.cjs').browserTools()
const { base, folder, uid, cookies } = JSON.parse(fs.readFileSync(0, 'utf8'))

async function run() {
  assert.equal(base, 'https://cloud.lab.apple1ab.site')
  assert.match(folder, /^(?:我的实验文件\/r73|我的项目\/r76)-check-[0-9a-f]{28}$/)
  assert.match(uid, /^[0-9a-f]{64}$/)
  const profile = '/remote.php/dav/files/' + uid + '/' + folder + '/train.py'
  const browser = await chromium.launch({
    executablePath: await chrome.executablePath(),
    env: Object.fromEntries(Object.entries(process.env).filter(([k]) => !/(all|https?)_proxy$/i.test(k))),
    args: ['--disable-quic', '--no-proxy-server',
      '--host-resolver-rules=MAP cloud.lab.apple1ab.site 192.168.1.206',
      ...chrome.args.filter(s => !/insecure|disable-web-security|ignore-certificate/.test(s))],
  })
  try {
    const ctx = await browser.newContext({ locale: 'zh-CN', serviceWorkers: 'block', reducedMotion: 'reduce' })
    await ctx.addCookies(cookies)
    const match = req => req.method() === 'PUT' && decodeURIComponent(new URL(req.url()).pathname) === profile
    await ctx.route('**/*', route => {
      const req = route.request()
      const url = new URL(req.url())
      if (url.origin !== base) return route.abort()
      const safe = ['GET', 'PROPFIND', 'HEAD', 'REPORT', 'OPTIONS'].includes(req.method())
      return safe || match(req) ? route.continue() : route.abort()
    })
    const page = await ctx.newPage()
    page.setDefaultTimeout(30000)
    async function visibleRow(label, stage) {
      const started = performance.now()
      try {
        // Files may render the extension separately or as part of the name.
        const row = label === 'mtime' || label === 'train'
          ? page.locator('[data-cy-files-list-row]').filter({ hasText: label })
          : page.getByText(label, { exact: true })
        await row.filter({ visible: true }).first().waitFor()
        console.log('PASS', stage, Math.round(performance.now() - started), 'ms')
      } catch (error) {
        console.error('Missing', stage, 'Files route', new URL(page.url()).pathname.startsWith('/apps/files/'),
          'row count', await page.locator('[data-cy-files-list-row]').count())
        throw error
      }
    }
    const result = await page.goto(base + '/apps/files/files?dir=' + encodeURIComponent('/' + folder),
      { waitUntil: 'domcontentloaded' })
    assert.equal(result.status(), 200)
    await visibleRow(folder.split('/')[1], 'QA folder')
    await visibleRow('mtime', 'existing file')
    await page.getByRole('button', { name: '新建', exact: true }).click()
    const upload = page.getByText('上传文件', {exact:true}).filter({visible:true}).first()
    await upload.waitFor()
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), upload.click()])
    const response = page.waitForResponse(res => match(res.request()))
    let sent
    page.on('request', req => { if (match(req)) sent = performance.now() })
    const start = performance.now()
    await chooser.setFiles('services/lab-runtime/internal/training/examples/train.py')
    const uploaded = await response
    const received = performance.now()
    assert.equal(uploaded.status(), 201)
    assert.ok(await uploaded.request().headerValue('x-oc-mtime'))
    await visibleRow('train', 'uploaded file')
    const visible = performance.now()
    const server = await uploaded.serverAddr()
    assert.equal(server?.ipAddress, '192.168.1.206')
    assert.ok(sent >= start && sent <= received)
    console.log('PASS Files web upload, client timestamp, HTTP 201 and visible file')
    console.log('LAN browser ms', JSON.stringify({
      selectionToRequest: Math.round(sent - start),
      requestToResponse: Math.round(received - sent),
      selectionToConfirmedRow: Math.round(visible - start),
    }))
  } finally {
    await browser.close()
  }
}

run().catch(e => { console.error(e.name, String(e.message).split('\n')[0].slice(0, 90)); process.exitCode = 1 })
