// First visit from a student browser. Ordinary sign-in for the dedicated QA account.
// Do not record network payloads, cookies, Keycloak forms, or file listings.
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const crypto = require('node:crypto')
const root = path.resolve(__dirname, '../../..')
const load = require('node:module').createRequire(path.join(root, 'target/sso-browser.VJsZ5H3b/package.json'))
const { chromium } = load('playwright-core'), chrome = load('@sparticuz/chromium')
const coder = 'https://coder.lab.apple1ab.site'
const idp = 'https://idp.lab.apple1ab.site'
const cloud = 'https://cloud.lab.apple1ab.site'
const portal = coder + '/lab/'
const fixture = {
  project: 'projects/第六组', script: 'train.py', args: ['--epochs', '20', '--name', '实验 A'],
  input: 'example/images', requirements: true, cpu: 1, memory_gib: 2, minutes: 30,
}
const encoded = Buffer.from(JSON.stringify(fixture)).toString('base64url')
const start = portal + 'training/new#train=' + encoded
const mount = '我的实验文件'
const targets = {
  exchange: [mount, '/apps/files/files?dir=' + encodeURIComponent('/' + mount)],
  datasets: ['打开公共数据集', '/apps/lab_library/datasets'],
  models: ['打开公共模型', '/apps/lab_library/models'],
  files: ['打开 Nextcloud 网盘', '/apps/files/files'],
}
const args = process.argv.slice(2)
const target = args[0] || 'exchange'
const fromHome = args.includes('--home')
const preview = args.find(a => a.startsWith('--preview='))?.slice(10)
const output = path.join(root, 'target/r66')
const prefix = (preview ? 'preview' : 'live') + '-' + target + (fromHome ? '-home' : '-cli')
const mapped = value => crypto.createHash('sha256').update('1_0_' + value).digest('hex')
let step = 'initial'
async function check() {
  process.umask(0o077)
  fs.mkdirSync(output, { recursive: true, mode: 0o700 })
  assert(Object.hasOwn(targets, target))
  if (preview) {
    const bundle = path.relative(root, fs.realpathSync(preview))
    assert(/^target\/(?:r66\/preview-\d+|r(?:66|68|69)\/portal-[0-9a-f]{40}\/web\/lab-portal\/dist)$/.test(bundle))
  }
  const account = JSON.parse(fs.readFileSync(path.join(root, 'target/r44-live.LoLYK9Ot/private/account.json')))
  assert(account.username === 'r44qaabf396' && !account.is_admin &&
    account.coder_user_id === '5453e237-fd55-41db-9610-4eb255ae3283')
  const browser = await chromium.launch({ executablePath: await chrome.executablePath(),
    env: { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(all|https?)_proxy$/i.test(k))),
      FONTCONFIG_PATH: path.join(root, 'target/review-fonts') },
    args: ['--disable-http2', '--no-proxy-server', '--disable-quic',
      ...chrome.args.filter(a => !/insecure|disable-web-security|ignore-certificate/.test(a))] })
  try {
    const ctx = await browser.newContext({ serviceWorkers: 'block', locale: 'zh-CN',
      colorScheme: fromHome ? 'light' : 'dark', reducedMotion: 'reduce', timezoneId: 'Asia/Shanghai' })
    ctx.setDefaultTimeout(16000)
    let forms = 0, callbacks = 0, leaks = 0, submits = 0
    const opened = new Set()
    const drawer = mapped(account.idp_user_id)
    ctx.on('request', r => {
      // Include the redirect chain, which bypasses Playwright's route handler.
      const u = new URL(r.url())
      const address = u.pathname + u.search
      if (address.includes(encoded.slice(0,70)) || address.includes('train.py') ||
          address.includes(encodeURIComponent('第六组')) || address.includes('example/images')) leaks++
      if (u.origin === coder && u.pathname.endsWith('/training/jobs') && r.method() === 'POST') submits++
    })
    ctx.on('response', r => {
      const u = new URL(r.url())
      if (u.origin === cloud && u.pathname.endsWith('/apps/user_oidc/code') && r.status() === 303) callbacks++
      if (u.origin === cloud && r.request().method() === 'PROPFIND' && r.status() === 207) {
        const dir = decodeURIComponent(u.pathname).replace(/\/$/, '')
        const base = '/remote.php/dav/files/' + drawer
        if (dir === base) opened.add('files')
        if (dir === base + '/' + mount) opened.add('exchange')
      }
    })
    await ctx.route('**/*', route => {
      const r = route.request(), u = new URL(r.url())
      if (![coder, idp, cloud].includes(u.origin)) return route.abort()
      if (!['GET', 'HEAD'].includes(r.method())) {
        const login = u.origin === idp && u.pathname === '/realms/lab-candidate/login-actions/authenticate' && r.method() === 'POST'
        const read = (u.origin === cloud && ['PROPFIND', 'REPORT'].includes(r.method())) ||
          (u.origin === coder && u.pathname === '/api/v2/authcheck' && r.method() === 'POST')
        if (login && !forms) forms++
        else if (!read) return route.abort()
      }
      if (preview && u.origin === coder) {
        if (r.resourceType() === 'document' && u.pathname.startsWith('/lab/')) return route.fulfill({path:path.join(preview,'index.html')})
        // Playwright only routes the first hop. On the last 303 the gateway
        // can return the current HTML with the previous hash. Map its two
        // hashed entry points to the candidate in this browser only.
        if (/^\/lab\/assets\/index-[\w-]+\.(js|css)$/.test(u.pathname)) {
          const assets=path.join(preview,'assets')
          const matches=fs.readdirSync(assets).filter(n=>n.startsWith('index-')&&n.endsWith(path.extname(u.pathname)))
          assert.equal(matches.length,1)
          return route.fulfill({path:path.join(assets,matches[0])})
        }
      }
      return route.continue()
    })
    const page = await ctx.newPage()
    step = 'first visit'
    await page.goto(fromHome ? portal : start, {waitUntil:'domcontentloaded'})
    const login = page.getByRole('link', {name: '实验室账号登录', exact: true})
    await login.waitFor()
    const saysExpired = await page.getByText('会话已过期', {exact:true}).count() > 0
    console.log('Initial expired message', saysExpired)
    for (const width of [1360, 390, 320]) {
      await page.setViewportSize({width, height: width > 700 ? 820 : 740})
      assert(await login.isVisible())
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
      await page.screenshot({path:path.join(output,prefix+'-entry-'+width+'.png')})
    }
    assert(!saysExpired)
    await page.setViewportSize({width: 1360, height: 820})
    step = 'Keycloak'
    await login.click()
    await page.locator('#username').waitFor()
    assert(page.url().startsWith(idp + '/realms/lab-candidate/'))
    assert((await page.locator('#password').evaluate(el=>el.form.action)).startsWith(idp+'/realms/lab-candidate/login-actions/'))
    await page.fill('#username', account.username)
    await page.fill('#password', account.password)
    await page.click('#kc-login')
    await page.waitForURL(portal+'**')
    step = 'portal after login'
    assert.equal(await page.evaluate(async () => (await (await fetch('/api/v2/users/me')).json()).id), account.coder_user_id)
    if (!fromHome) {
      const project = page.getByLabel('项目目录', {exact:true})
      await project.waitFor()
      const preserved = (await project.inputValue()) === fixture.project
      console.log('CLI draft after login', preserved)
      assert(preserved)
      assert.equal(await page.getByLabel('运行命令', {exact:true}).inputValue(),'python train.py --epochs 20 --name "实验 A"')
      assert.equal(await page.getByLabel('只读数据目录', {exact:true}).inputValue(),fixture.input)
      assert(await page.getByRole('checkbox',{name:/requirements/}).isChecked())
      assert.equal(await page.getByLabel('最长运行时间（分钟）').inputValue(),'30')
      assert(await page.evaluate(() => sessionStorage.getItem('lab-portal.training-entry') === null))
      await page.goto(portal,{waitUntil:'domcontentloaded'})
    }
    step = 'portal to cloud'
    const [label, destination] = targets[target]
    const open = page.locator('main .desk-files').getByRole('link',{name:label,exact:true})
    await open.waitFor()
    const expected=new URL('/apps/user_oidc/login/1',cloud)
    expected.searchParams.set('redirectUrl',destination)
    assert.equal(await open.getAttribute('href'),expected.href)
    assert.equal(callbacks,0)
    const [tab] = await Promise.all([ctx.waitForEvent('page'),open.click()])
    await tab.waitForLoadState('domcontentloaded')
    step = 'single sign on'
    const back=tab.getByRole('link',{name:'实验室门户（新标签页）',exact:true})
    await back.waitFor()
    const url=new URL(tab.url())
    assert.equal(url.origin,cloud)
    assert.equal(callbacks,1)
    assert.equal(forms,1)
    assert.equal(await tab.evaluate(async () => {
      const r=await fetch('/ocs/v2.php/cloud/user?format=json',{headers:{'OCS-APIRequest':'true'}})
      return (await r.json()).ocs.data.id
    }),drawer)
    console.log('PASS one form, Coder and Cloud same student')
    step = 'named file location'
    const verifyDestination = async (p, name) => {
      const url = new URL(p.url())
      assert.equal(url.origin, cloud)
      assert.equal(url.pathname.replace(/\/$/, ''), targets[name][1].split('?')[0])
      if (['files','exchange'].includes(name)) {
        if (name === 'exchange') assert.equal(url.searchParams.get('dir'), '/' + mount)
        for (let i=0;!opened.has(name) && i<40;i++) await p.waitForTimeout(250)
        assert(opened.has(name))
      } else await p.waitForSelector('#lab-library-upload:enabled')
      assert(await p.evaluate(()=>!window.opener))
    }
    await verifyDestination(tab, target)
    console.log('PASS first Nextcloud visit', target)
    step = 'return to portal'
    const [next]=await Promise.all([ctx.waitForEvent('page'),back.press('Enter')])
    await next.waitForURL(portal)
    await next.locator('main .desk-grid').waitFor()
    assert(await next.evaluate(()=>!window.opener))
    assert(await back.isVisible() && await open.isVisible())
    step = 'existing Cloud session'
    const other = {exchange:'models', models:'files', datasets:'exchange', files:'datasets'}[target]
    const more = next.locator('main .desk-files').getByRole('link',{name:targets[other][0],exact:true})
    opened.clear()
    const [warm] = await Promise.all([ctx.waitForEvent('page'),more.click()])
    await warm.getByRole('link',{name:'实验室门户（新标签页）',exact:true}).waitFor()
    await verifyDestination(warm, other)
    console.log('PASS existing Nextcloud session', other)
    assert.equal(leaks,0)
    assert.equal(submits,0)
    assert.equal(forms,1)
    assert.equal(callbacks,1)
    console.log('PASS original document kept, return, no task submission or draft in network URLs')
  } finally {await browser.close()}
}
check().catch(e=>{ console.error('FAIL',step,e.name,e.stack?.match(/student\.cjs:(\d+)/)?.[1]||'');process.exitCode=1 })
