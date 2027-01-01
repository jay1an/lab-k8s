// One real QA session. The Python driver supplies the one permitted write.
// All other navigations, submissions and retries remain read-only.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const { chromium, chrome } = require('../local/browser/launch.cjs').browserTools()

const origin = 'https://coder.lab.apple1ab.site'
const api = origin + '/api/v2/lab/platform'
const config = JSON.parse(fs.readFileSync(0, 'utf8'))
const { action, cards, owner, cookies, key, body, request, task } = config
const uuid = /^[0-9a-f-]{36}$/

async function student(browser) {
  assert([1, 2, 4].includes(cards))
  assert(['check', 'request', 'submit', 'missing', 'verify', 'choose', 'manual', 'minimum'].includes(action))
  const ctx = await browser.newContext({
    locale: 'zh-CN', timezoneId: 'Asia/Shanghai', serviceWorkers: 'block',
    viewport: { width: 390, height: 844 }, reducedMotion: 'reduce', colorScheme: 'dark',
  })
  await ctx.addCookies(cookies)
  if (config.project) await ctx.addCookies(config.project.cookies)
  const target = action === 'request' ? api + '/requests' : ['submit', 'missing'].includes(action) ? api + '/training/jobs' : null
  let signedIn = false, allowed = false, sent = false, blocked = false
  await ctx.route('**/*', async route => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin !== origin) {
      if (config.project) return require('../r71/picker.cjs').routeCloud(route, url)
      return route.abort()
    }
    if (req.method() === 'GET' || req.method() === 'HEAD' ||
        (req.method() === 'POST' && url.pathname === '/api/v2/authcheck')) return route.continue()
    try {
      assert(signedIn && allowed && !sent && target && req.method() === 'POST' && req.url() === target)
      assert.deepEqual(req.postDataJSON(), body)
      const headers = req.headers()
      assert(headers['x-lab-csrf'] && uuid.test(headers['idempotency-key']) && uuid.test(key))
      sent = true
      // The checkpointed key also covers a crash after a successful write.
      return route.continue({ headers: { ...headers, 'idempotency-key': key } })
    } catch {
      blocked = true
      return route.abort()
    }
  })
  const page = await ctx.newPage()
  page.setDefaultTimeout(12000)
  const button = name => page.getByRole('button', { name, exact: true })
  const link = name => page.getByRole('link', { name, exact: true })
  async function open(path) {
    const [identity] = await Promise.all([
      page.waitForResponse(r => r.url() === api + '/me' && r.ok()),
      page.goto(origin + '/lab' + path, { waitUntil: 'domcontentloaded' }),
    ])
    const { subject } = await identity.json()
    assert(subject.coder_user_id === owner && !subject.is_admin && subject.status === 'active')
    signedIn = true
  }
  async function confirm(name) {
    assert(!sent && !blocked)
    allowed = true
    const [reply] = await Promise.all([
      page.waitForResponse(r => r.url() === target && r.request().method() === 'POST'),
      button(name).click(),
    ])
    allowed = false
    assert(sent && !blocked && reply.status() === 201)
    const item = await reply.json()
    assert(uuid.test(item.id))
    return item.id
  }
  if (action === 'verify') {
    await open('/requests/' + request)
    await page.getByText(/^已用尽$|^已过期$/).waitFor()
    assert.equal(await link('新建 GPU 任务').count(), 0)
    if (config.missingCheckpoint) {
      assert(uuid.test(config.missingCheckpoint) && uuid.test(config.continuedFrom))
      await open('/training/' + config.missingCheckpoint)
      const reason = { checkpoint_missing: /原任务中没有找到断点/, checkpoint_invalid: /目录不完整/ }[config.rejection[1]]
      assert(reason)
      await page.getByText(reason).first().waitFor()
      await link('重新选择断点').click()
      await page.waitForURL('**/training/new?resume=' + config.continuedFrom)
      assert.equal(await button('自动查找').getAttribute('aria-pressed'), 'true')
      assert.equal(await page.getByLabel('断点路径', { exact: true }).count(), 0)
    }
    await open('/training/' + task)
    if (config.continuedFrom || cards === 4) {
      await button('复制基础命令').waitFor()
      assert.equal(await button('复制命令').count(), 0)
    }
    if (cards === 4 && config.project) {
      await page.locator('dd').filter({ hasText: /^torchrun$/ }).first().waitFor()
    }
    if (config.continuedFrom) {
      assert(uuid.test(config.continuedFrom))
      assert.equal(await link('原任务').getAttribute('href'), '/lab/training/' + config.continuedFrom)
      await button('复制断点摘要').waitFor()
    }
    const result = page.getByRole('link', { name: /^在网盘查看结果/ }).first()
    const url = new URL(await result.getAttribute('href'))
    assert.equal(url.origin, 'https://cloud.lab.apple1ab.site')
    const next = new URL(url.searchParams.get('redirectUrl'), url)
    assert.equal(next.origin, url.origin)
    assert.equal(next.searchParams.get('dir'), '/训练结果/' + task)
    await button('整理文件').click()
    await page.getByText('~/LabRuns/' + task + '/', {exact: true}).waitFor()
    await button('复制查看命令').waitFor()
    await page.getByText('console.log', {exact: true}).first().waitFor()
    await open('/storage')
    await page.getByRole('heading', { name: '工作区个人盘', exact: true }).waitFor()
    await page.getByRole('heading', { name: '我的实验文件', exact: true }).waitFor()
    for (const width of [390, 1360]) {
      await page.setViewportSize({width, height: 844})
      for (const label of ['个人盘', '实验盘']) {
        const meter = page.getByRole('meter', { name: label + '使用量', exact: true })
        await meter.waitFor({timeout: 65000})
        const stats = await meter.evaluate(el => ({
          used: el.value, total: el.max,
          time: el.previousElementSibling?.innerText.includes('更新于'),
          available: el.previousElementSibling?.innerText.includes('可用'),
        }))
        assert(stats.used >= 0 && stats.used < stats.total && stats.time && stats.available)
      }
      assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth + 1))
    }
    assert(!blocked && !sent)
    return 'verified'
  }

  if (action === 'manual') {
    await open('/training/new')
    await require('./training-selection.cjs').manual(page)
    assert(!sent && !blocked)
    return 'verified'
  }
  if (config.project?.parent) {
    const { parent } = config.project
    assert(uuid.test(parent) && ['choose', 'submit', 'missing'].includes(action))
    await open('/training')
    const row = page.locator('#task-' + parent).locator('..')
    await row.getByRole('link', { name: /^继续训练/ }).click()
    await page.waitForURL('**/training/new?resume=' + parent)
    await page.getByRole('heading', { name: '继续训练', exact: true }).waitFor()
    assert.equal(await button('自动查找').getAttribute('aria-pressed'), 'true')
    assert.equal(await page.getByLabel('脚本接收方式', { exact: true }).inputValue(), '--resume')
    await page.getByText('projects/' + config.project.name, { exact: true }).waitFor()
    await page.getByText('/exchange/' + config.project.dataName, { exact: true }).waitFor()
    if (action === 'choose') {
      await link(cards === 1 ? '申请 GPU' : '申请 ' + cards + ' 张 GPU').waitFor()
      assert(!sent && !blocked)
      return 'verified'
    }
    if (body.resume.path) {
      assert(['outputs/absent.ckpt', 'outputs/checkpoint-19', 'outputs/checkpoint-20'].includes(body.resume.path))
      await button('指定路径').click()
      const path = page.getByLabel('断点路径', { exact: true })
      if (body.resume.path === 'outputs/checkpoint-19') {
        await path.fill(body.resume.path + '/pytorch_model-00001-of-00002.bin')
        await button('使用完整目录').waitFor()
        assert(await button('用单次授权续训').isDisabled())
        assert(!sent && !blocked)
        await button('使用完整目录').click()
        assert.equal(await path.inputValue(), body.resume.path)
      } else {
        await path.fill(body.resume.path)
      }
    }
    if (body.resume.argument !== '--resume') {
      await page.getByLabel('脚本接收方式', { exact: true }).selectOption(body.resume.argument)
    }
    await button('用单次授权续训').click()
    const dialog = page.getByRole('dialog')
    await dialog.getByText('续训断点', { exact: false }).waitFor()
    if (body.resume.path) await dialog.getByText(body.resume.path, { exact: true }).waitFor()
    await dialog.getByText('本次使用 ' + cards + ' 张 GPU，最长 5 分钟', { exact: true }).waitFor()
    return confirm('确认提交')
  }
  if (action === 'choose') {
    await open('/training/new')
    await require('./training-selection.cjs').chooseWithDelayedScript(ctx, page, config.project)
    assert(!sent && !blocked)
    return 'verified'
  }
  if (config.originalExample) {
    const parent = config.originalExample
    assert(uuid.test(parent) && ['submit', 'check', 'request'].includes(action))
    await open('/training/' + parent)
    await link('继续训练').click()
    await page.waitForURL('**/training/new?resume=' + parent)
    await page.getByRole('heading', { name: '从上次保存的轮次继续' }).waitFor()
    assert.equal(await button('指定路径').count(), 0)
  } else if (action === 'submit') {
    await open('/requests/' + request)
    await page.getByRole('heading', { name: '临时授权', exact: true }).waitFor()
    await link('新建 GPU 任务').click()
    if (config.project) {
      await require('./training-selection.cjs').choose(ctx, page, config.project)
      await button('用单次授权提交').click()
      const dialog = page.getByRole('dialog')
      await dialog.getByText(body.project, { exact: true }).waitFor()
      const launcher = { 1: 'python', 2: 'torchrun --nproc-per-node=2', 4: 'torchrun --nnodes=2 --nproc-per-node=2' }
      const command = config.project.command.replace(/^python /, launcher[cards] + ' ')
      await dialog.getByText(command, { exact: true }).waitFor()
      await dialog.getByText('/exchange/' + body.input, { exact: true }).waitFor()
      await dialog.getByText('本次使用 ' + cards + ' 张 GPU，最长 5 分钟', { exact: true }).waitFor()
      return confirm('确认提交')
    }
    await button('试用示例').click()
  } else {
    await open('/training/new?example=linear')
  }
  const mode = cards === 4 ? '双机 4 卡' : cards === 2 ? '双卡 DDP' : '单卡'
  if (!config.originalExample) {
    await button(mode).click()
    assert.equal(await button(mode).getAttribute('aria-pressed'), 'true')
  }
  if (cards === 4) {
    await page.getByText('每台 1 核 CPU · 2 GiB 内存', {exact: true}).waitFor()
    for (const width of [320, 1360, 390]) {
      await page.setViewportSize({width, height: 844})
      assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth + 1), 'overflow at ' + width)
      assert(await button(mode).isVisible())
    }
  }
  if (action === 'minimum') {
    assert.equal(cards, 4)
    await page.getByText(/双机训练至少需要 2 核 CPU 和 4 GiB 内存/).waitFor()
    assert.equal(await link('申请 4 张 GPU').count(), 0)
    await button('双卡 DDP').click()
    await link('申请 2 张 GPU').waitFor()
    assert(!blocked && !sent)
    return 'verified'
  }
  if (action === 'submit') {
    await button(config.originalExample ? '用单次授权续训' : '用单次授权运行示例').click()
    const dialog = page.getByRole('dialog')
    await dialog.getByText('本次使用 ' + cards + ' 张 GPU，最长 5 分钟', { exact: true }).waitFor()
    await dialog.getByText('已批准 ' + cards + ' 张 GPU，最长 5 分钟', { exact: true }).waitFor()
    return confirm('确认提交')
  }
  const apply = link(cards > 1 ? '申请 ' + cards + ' 张 GPU' : '申请 GPU')
  const url = new URL(await apply.getAttribute('href'), origin)
  assert(url.origin === origin && url.pathname === '/lab/requests/new')
  assert.equal(url.searchParams.get('minutes'), '5')
  assert.equal(url.searchParams.get('cards') ?? '1', String(cards))
  await open(url.pathname.slice(4) + url.search)
  await page.getByText('本次训练共 ' + cards + ' 张 GPU · 5 分钟', { exact: true }).waitFor()
  assert.equal(await page.getByLabel('运行时长（分钟）').inputValue(), '5')
  assert(!sent && !blocked)
  if (action === 'check') return 'verified'
  await page.getByLabel(/申请用途/).fill(body.reason)
  return confirm('提交申请')
}

async function run() {
  const browser = await chromium.launch({
    executablePath: await chrome.executablePath(),
    env: { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(all|https?)_proxy$/i.test(k))),
      ...(fs.existsSync('target/review-fonts/fonts.conf') ? {FONTCONFIG_PATH: process.cwd()+'/target/review-fonts'} : {}) },
    args: ['--disable-http2', '--disable-quic', '--no-proxy-server',
      ...chrome.args.filter(arg => !/insecure|disable-web-security|ignore-certificate/.test(arg))],
  })
  try {
    console.log(action === 'approve' ? await require('./approval.cjs')(browser, config) : await student(browser))
  } finally {
    await browser.close()
  }
}

run().catch(error => {
  // Never echo a Playwright stack with headers or the response body.
  console.error('Browser check failed', action, error.name, error.message.match(/net::[A-Z_]+/)?.[0] ?? '',
    error.stack?.match(/(?:student|training-selection|approval)\.cjs:\d+/)?.[0] ?? '')
  process.exitCode = 1
})
