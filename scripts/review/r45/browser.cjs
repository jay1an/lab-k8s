// Run from the isolated archive root with browser dependencies installed there.
const {createRequire} = require('node:module')
const load = createRequire(process.cwd() + '/package.json')
const {chromium} = load('playwright-core')
const chrome = load('@sparticuz/chromium')
const assert = require('node:assert/strict')
process.env.VITE_ALLOW_FIXTURE = 'true'

async function review() {
  const root = process.cwd() + '/web/lab-portal'
  const vite = await import(root + '/node_modules/vite/dist/node/index.js')
  const server = await vite.createServer({root, cacheDir: process.cwd() + '/vite-cache',
    server: {host: '127.0.0.1', port: 5187}, logLevel: 'error'})
  let browser
  try {
    await server.listen()
    const origin = new URL(server.resolvedUrls.local[0]).origin
    browser = await chromium.launch({args: chrome.args, executablePath: await chrome.executablePath()})
    console.log('Chromium', browser.version())
    const p = await browser.newPage()
    p.setDefaultTimeout(5000)
    const errors = []
    p.on('pageerror', e => errors.push(e.message))
    await p.context().route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin !== origin || route.request().method() !== 'GET') {
        errors.push('unexpected request')
        return route.abort()
      }
      if (url.pathname === '/templates') return route.fulfill({body:'Coder handoff', contentType:'text/html'})
      return route.continue()
    })
    const visit = async (path, persona = 'onboarding') => {
      await p.goto(origin + '/lab/' + path + (path.includes('?') ? '&' : '?') + 'mode=fixture&persona=' + persona)
      await p.getByText('Demo ' + persona, {exact:true}).first().waitFor()
      assert.equal(await p.getByRole('link', {name:/公共资料|资料库/}).count(), 0)
    }
    const disk = p.getByRole('link', {name:'查看个人磁盘', exact:true}).first()
    const selector = p.getByRole('combobox', {name:'工作区类型'})
    const failures = []
    for (const path of ['', 'requests/new', 'requests/new?pool=cpu']) {
      await visit(path)
      await disk.waitFor()
      assert.equal(await p.locator('a[href="/templates"]').filter({hasText:'创建工作区'}).count(), 0)
      const before = p.url()
      await disk.click()
      const dest = new URL(p.url()).pathname
      const ok = dest === '/lab/storage' && await p.getByRole('heading',{name:'个人磁盘',level:1,exact:true}).waitFor().then(() => true)
      console.log('disk', path || '/', dest, ok ? 'PASS' : 'FAIL')
      if (!ok) failures.push(path || '/')
      await p.goBack()
      await disk.waitFor()
      assert.equal(p.url(), before)
    }
    await visit('storage')
    await p.getByRole('heading',{name:'个人磁盘',level:1,exact:true}).waitFor()
    await visit('requests/new')
    await selector.press('ArrowDown')
    await p.waitForURL('**/requests/new?pool=gpu-standard')
    console.log('keyboard skips CPU, opens standard GPU')
    for (const path of ['', 'requests/new']) {
      await visit(path)
      await disk.waitFor()
      await p.evaluate(() => history.replaceState(null,'',location.href.replace('onboarding','basic')))
      await p.reload()
      const cpu = p.getByRole('heading', {name:path ? 'CPU 工作区' : 'CPU 池',exact:true})
      await cpu.locator('xpath=ancestor::article').getByRole('link',{name:'创建工作区'}).click()
      await p.waitForURL(origin + '/templates')
      console.log('ready after fixture reload', path || '/', 'templates intercepted')
    }
    await visit('requests/new','basic')
    await selector.press('ArrowDown')
    await p.waitForURL(origin + '/templates')
    await visit('guide','basic')
    await p.getByRole('heading',{name:'校内试用指南'}).waitFor()
    await visit('workspaces','basic')
    await p.getByText('已停止',{exact:true}).first().waitFor()
    await p.getByText('查看连接方式',{exact:true}).first().click()
    await p.getByText(/网页终端|桌面 VS Code/).first().waitFor()
    await p.reload()
    await p.getByText('查看连接方式',{exact:true}).first().waitFor()
    console.log('basic keyboard, guide, running/stopped fixtures, connection panel, reload PASS')
    assert.deepEqual(errors, [])
    assert.deepEqual(failures, [], 'disk navigation failed on ' + failures.join(', '))
  } finally {
    await browser?.close()
    await server.close()
  }
}
review().catch(e => {console.error(e); process.exitCode = 1})
