// Use the same QA session as the server tests. Only form reads, Files
// listings and the download of our own randomly named model are permitted.
const fs = require('node:fs')
const path = require('node:path')
const { createHash } = require('node:crypto')
const assert = require('node:assert/strict')
const { chromium, chrome } = require('../local/browser/launch.cjs').browserTools()
const { cookies, portalCookies, host, base, fixture, preview, mobile } = JSON.parse(fs.readFileSync(0, 'utf8'))
const { name, task, weight, sha } = fixture
const width = mobile ? 360 : 1360
let stage = 'open'

function allowed(req, url) {
  if (url.origin === base) {
    return ['GET', 'HEAD', 'OPTIONS', 'PROPFIND', 'REPORT'].includes(req.method()) ||
      (req.method() === 'POST' && url.pathname.replace('/index.php/', '/') === '/apps/portal_link/pick/list')
  }
  return url.origin === host && (['GET', 'HEAD'].includes(req.method()) ||
    (req.method() === 'POST' && url.pathname === '/api/v2/authcheck'))
}

async function shot(page, selector, key) {
  const area = page.locator(selector).first()
  await area.waitFor()
  await page.evaluate(() => document.fonts.ready)
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0)
  assert(await area.evaluate(el => el.scrollWidth <= el.clientWidth + 1))
  const prefix = preview ? 'preview' : 'live'
  await area.screenshot({ path: 'target/r76/' + prefix + '-' + width + '-' + key + '.png' })
  console.log('PASS', key, 'at', width)
}

async function popup(ctx, link, marker) {
  const [page] = await Promise.all([ctx.waitForEvent('page'), link.click()])
  await marker(page).waitFor()
  assert.equal(new URL(page.url()).origin, base)
  assert(await page.evaluate(() => !window.opener))
  return page
}

const row = (page, text) => page.locator('[data-cy-files-list-row]').filter({hasText:text}).first()

async function choose(ctx, page, input) {
  stage = input ? 'input picker' : 'project picker'
  const label = input ? '只读数据目录' : '项目目录'
  const button = page.getByRole('button', {name:'从网盘选择' + label, exact:true})
  const chooser = await popup(ctx, button, p => p.locator('#lab-picker'))
  const drives = chooser.locator('.pick-drives')
  const tab = label => drives.getByRole('button', {name:label, exact:true})
  await drives.locator('[aria-pressed=true]').waitFor()
  assert.equal(await tab('我的项目').getAttribute('aria-pressed'), 'true')
  await chooser.locator('#pick-search').fill(name)
  const project = chooser.locator('.pick-open').filter({hasText:name})
  await project.click()
  const action = chooser.getByRole('button', { name:input ? '选用目录 data' : '使用脚本 train.py', exact:true })
  await action.waitFor()
  assert.equal(new URL(await chooser.locator('#pick-files').getAttribute('href'), base).searchParams.get('dir'),
    '/我的项目/' + name)
  if (!input) {
    await tab('我的实验文件').click()
    await chooser.locator('#pick-list[aria-label="我的实验文件"]:not([aria-busy])').waitFor({state:'attached'})
    assert.equal(new URL(await chooser.locator('#pick-files').getAttribute('href'), base).searchParams.get('dir'), '/我的实验文件')
    await tab('我的项目').click()
    await action.waitFor()
    await shot(chooser,'#lab-picker','picker')
  }
  await Promise.all([chooser.waitForEvent('close'), action.click()])
  await page.bringToFront()
}

async function inspect(ctx) {
  const page = await ctx.newPage()
  const field = label => page.getByLabel(label, { exact: true })
  stage = 'personal disk'
  await page.goto(host + '/lab/storage', {waitUntil:'domcontentloaded'})
  const projects = page.getByRole('link', {name:'在网盘打开我的项目', exact:true})
  await projects.waitFor()
  await shot(page, '.disk-main', 'disk')
  stage = 'project files via OIDC'
  const browse = await popup(ctx, projects, p => row(p,name))
  await browse.close()
  console.log('PASS personal drive link')
  await page.goto(host + '/lab/training/new', {waitUntil:'domcontentloaded'})
  await field('运行命令').fill('python old.py --epochs 12')
  await choose(ctx, page, false)
  assert.equal(await field('项目目录位置').inputValue(), 'home')
  assert.equal(await field('项目目录').inputValue(), 'projects/' + name)
  assert.equal(await field('运行命令').inputValue(), 'python train.py --epochs 12')
  await choose(ctx, page, true)
  assert.equal(await field('数据目录位置').inputValue(), 'project')
  assert.equal(await field('只读数据目录').inputValue(), 'data')
  assert.equal(await page.locator('#task-input-location bdi').textContent(), '~/projects/' + name + '/data')
  await shot(page, '.task-sheet','selected')
  stage = 'task output'
  await page.goto(host + '/lab/training/' + task, { waitUntil:'domcontentloaded' })
  const output = page.getByRole('link', {name:'在网盘查看结果', exact:true})
  await output.waitFor()
  await shot(page, '.task-location','output')
  stage = 'open task result via OIDC'
  const result = await popup(ctx, output, p => row(p,'outputs'))
  assert(await row(result,'train').isVisible())
  assert.equal(await row(result,'console.log').count(), 0)
  stage = 'open outputs'
  await row(result, 'outputs').getByText('outputs', {exact:true}).first().click()
  const file = row(result,weight.split('.')[0])
  await file.waitFor()
  stage = 'download model'
  await file.locator('button.button-vue').last().click()
  const [download] = await Promise.all([
    result.waitForEvent('download'),
    result.getByText('下载', {exact:true}).filter({visible:true}).first().click(),
  ])
  assert.equal(download.suggestedFilename(), weight)
  const actual = createHash('sha256').update(fs.readFileSync(await download.path())).digest('hex')
  assert.equal(actual, sha)
  await download.delete()
  await result.close()
  console.log('PASS result link to exact task and model browser download SHA-256')
}

async function run() {
  assert.equal(base,'https://cloud.lab.apple1ab.site')
  assert.equal(host,'https://coder.lab.apple1ab.site')
  assert.match(name,/^r76-check-[a-f0-9]{28}$/)
  const browser = await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
      ...(fs.existsSync('target/review-fonts/fonts.conf') ? {FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'} : {})},
    args:['--disable-http2','--host-resolver-rules=MAP coder.lab.apple1ab.site 192.168.1.206, MAP cloud.lab.apple1ab.site 192.168.1.206',
      '--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  try {
    const ctx = await browser.newContext({serviceWorkers:'block', locale:'zh-CN',timezoneId:'Asia/Shanghai',
      viewport:{width, height:mobile ? 800 : 900}, reducedMotion:'reduce', colorScheme:mobile ? 'dark':'light'})
    ctx.setDefaultTimeout(15000)
    await ctx.addCookies([...cookies,...portalCookies])
    await ctx.route('**/*',route=>{
      const req = route.request(), u = new URL(req.url())
      if (!allowed(req,u)) return route.abort()
      if (preview && u.origin === host) {
        if (req.resourceType() === 'document' && u.pathname.startsWith('/lab/')) return route.fulfill({path:path.join(preview,'index.html')})
        if (/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(u.pathname)) return route.fulfill({path:path.join(preview,u.pathname.slice(5))})
      }
      return route.continue()
    })
    ctx.on('page', p => p.on('pageerror', err => console.log('page error',err.name)))
    try {
      await inspect(ctx)
    } catch(err) {
      console.log('stage',stage,'failed',err.name, err.stack.split('\n').find(l=>l.includes('browser.cjs:'))?.split('browser.cjs:')[1])
      for (const p of ctx.pages()) {
        const section = new URL(p.url()).pathname.split('/').slice(0,3)
        console.log('page',section,'rows',await p.locator('[data-cy-files-list-row]').count())
        if (await p.locator('#lab-picker').count()) {
          console.log('drives', await p.locator('.pick-drives button').evaluateAll(nodes => nodes.map(n => [n.dataset.drive, n.getAttribute('aria-pressed')])), 'rows',await p.locator('#pick-list .pick-row').count())
        }
        if (await row(p,weight.split('.')[0]).count()) {
          console.log('model row controls', await row(p,weight.split('.')[0]).locator('a,button').evaluateAll(nodes => nodes.map(n => [n.tagName,n.getAttribute('data-cy-files-list-row-action'),n.className.slice(0,80)])))
        }
      }
      process.exitCode = 1
    }
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error('browser setup', error.name); process.exitCode = 1 })
