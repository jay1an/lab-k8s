/**
 * Test a production build while GPU capacity changes. All API data is local.
 * No credentials, network pass-through, workspace creation or hardware use.
 * Run from repo root with node scripts/review/r71/workspace.cjs <dist> <screens>.
 */
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { launchPreview, checkChinese } = require('../local/browser/launch.cjs')
const [dist, output] = process.argv.slice(2)
const origin = 'https://coder.lab.apple1ab.site'
const platform = '/api/v2/lab/platform'
const gpu = 'tesla-t4-16gb'

function responses(test) {
  const me = structuredClone(require('../../../web/lab-portal/src/fixtures/me/me-basic.json'))
  if (test.otherOwner) {
    me.subject.coder_user_id = me.home.coder_user_id = '22222222-2222-4222-8222-222222222222'
    me.subject.display_name = 'Another Student'
    me.subject.username = 'other-student'
  }
  const pending = {
    id: '880d6d34-b983-40ca-91f7-dba146c3d713', subject_id: me.subject.coder_user_id,
    pool: 'gpu-standard', gpu_scope: 'tier_extra', status: 'PENDING', duration_seconds: 21600,
    spec: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 2, gpu_premium: 0 },
    reason: '图像分类训练', created_at: '2026-12-01T01:00:00Z', updated_at: '2026-12-01T01:00:00Z',
  }
  const cards = test.authorized ? 2 : 0
  me.usage.limits.gpu_standard = cards
  me.usage.effective.gpu_standard = cards
  const type = {
    type_id: gpu, product_name: 'Tesla T4', tier: 'standard', vendor: 'NVIDIA',
    whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: test.free !== null,
    total: 4, available: test.free, max_single_node: test.free === null ? null : Math.min(test.free, 2),
    memory_bytes: 16 * 2 ** 30, visible_memory_bytes: 15 * 2 ** 30,
  }
  return {
    '/me': me,
    '/me/gpu-credits': require('../local/browser/credits.cjs').credits(),
    '/requests': { items: test.pending ? [pending] : [], next_cursor: null },
    ['/requests/' + pending.id]: pending,
    '/me/storage-access': { datasets: true, models: true, exchange_bytes: 0 },
    '/training/capabilities': { enabled: true, gpu_count: 1, gpu_type: gpu, max_active: 1, max_minutes: 1440 },
    '/me/gpu-authorizations': {
      items: [], account_limit_cards: cards, account_used_cards: 0, account_remaining_cards: cards,
      pools: { 'gpu-standard': { pool: 'gpu-standard', extra_cards: 0, effective_limit_cards: cards,
        base_cards: cards, remaining_cards: cards, account_limit_cards: cards,
        account_used_cards: 0, account_reserved_cards: 0 } },
    },
    '/gpu-types': { items: [type] },
    '/workspace-images': { items: [{
      template_slug: 'lab-gpu-t4', template_version_id: '09b2e09b-e493-48ce-9b66-1f586c526fc0',
      pool: 'gpu-standard', default: true, environment: 'gpu-t4-pytorch', jupyter: true,
      label: 'GPU · PyTorch', gpu_type_ids: [gpu], max_gpu_cards: 2,
    }, {
      template_slug: 'lab-gpu-other', template_version_id: 'ba03835b-06fb-496b-b812-5715bac99725',
      pool: 'gpu-standard', default: false, environment: 'gpu-t4-pytorch', jupyter: true,
      label: '备用 PyTorch', gpu_type_ids: [gpu], max_gpu_cards: 2,
    }].slice(0, test.removeOther ? 1 : 2) },
  }
}

async function serve(route, test) {
  const request = route.request()
  const url = new URL(request.url())
  const file = url.pathname
  if (url.origin === origin && request.method() === 'GET') {
    if (request.resourceType() === 'document' && file.startsWith('/lab/')) {
      return route.fulfill({ path: path.join(dist, 'index.html') })
    }
    if (/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(file)) {
      return route.fulfill({ path: path.join(dist, file.slice(5)) })
    }
    const reply = responses(test)
    const key = file.slice(platform.length)
    if (file.startsWith(platform) && Object.hasOwn(reply, key)) return route.fulfill({ json: reply[key] })
  }
  test.errors.push(request.method() + ' ' + file)
  return route.abort()
}

async function verifyReturn(page, test, inspect, refreshWith) {
  const apply = page.getByRole('link', { name: '申请 2 张 GPU', exact: true })
  const resume = page.getByRole('link', { name: '返回创建工作区' })
  const name = page.getByLabel('工作区名称')
  const memory = page.getByLabel('内存（GiB）')
  const cpu = page.getByLabel('CPU（核）')
  const count = page.getByLabel('整卡数量')
  const stop = page.getByLabel('自动停止', { exact: true })
  const submit = page.getByRole('button', { name: '创建并启动' })
  const detour = async () => {
    test.authorized = false
    await refreshWith(2)
    await apply.click()
    await page.getByRole('heading', { name: '申请额外 GPU' }).waitFor()
    assert.equal(await count.inputValue(), '2')
    assert(!await page.evaluate(() => JSON.stringify([location.href, history.state, localStorage, sessionStorage])
      .includes('model-bench')))
  }
  await cpu.fill('3')
  await count.selectOption('2')
  await detour()
  await inspect('apply')
  test.pending = true
  await resume.click()
  const detail = page.getByRole('link', { name: '查看申请', exact: true })
  await detail.waitFor()
  assert.equal(await apply.count(), 0)
  assert.equal(await submit.count(), 0)
  await inspect('waiting')
  await detail.click()
  await page.getByText('图像分类训练').waitFor()

  // Approval and an unrelated student taking a GPU happen during the detour.
  test.pending = false
  test.authorized = true
  test.free = 1
  await resume.click()
  await page.getByText(/当前最多可选 1 张/).waitFor()
  assert.equal(await count.inputValue(), '2')
  assert.equal(await name.inputValue(), 'model-bench')
  assert.equal(await memory.inputValue(), '6')
  assert.equal(await cpu.inputValue(), '3')
  assert.equal(await stop.inputValue(), '1')
  assert(await submit.isDisabled())
  await refreshWith(2)
  await submit.waitFor()
  assert(await submit.isEnabled())

  // The catalogue may have changed. Never silently switch to another image.
  const image = page.getByLabel('基础环境')
  await image.selectOption({ label: '备用 PyTorch' })
  await detour()
  test.authorized = true
  test.removeOther = true
  await page.getByRole('link', { name: '取消', exact: true }).click()
  await page.getByText('所选环境已不可用').waitFor()
  assert.equal(await image.inputValue(), '')
  assert(await submit.isDisabled())
  assert.equal(await name.inputValue(), 'model-bench')
  await image.selectOption({ label: 'GPU · PyTorch' })
  assert(await submit.isEnabled())

  // User change in the same tab must drop the draft, even when going Back.
  await detour()
  test.otherOwner = true
  await page.evaluate(() => window.dispatchEvent(new Event('lab-portal:refresh')))
  await resume.waitFor({ state: 'detached' })
  await page.goBack()
  await name.waitFor()
  assert.notEqual(await name.inputValue(), 'model-bench')
  assert.equal(await memory.inputValue(), '2')
  assert.equal(await cpu.inputValue(), '1')
  await page.getByRole('link', { name: '申请 1 张 GPU', exact: true }).waitFor()
  assert.equal(await submit.count(), 0)
}

async function verify(browser, width, scheme) {
  const test = { free: 4, authorized: true, errors: [] }
  const context = await browser.newContext({
    locale: 'zh-CN', timezoneId: 'Asia/Shanghai', serviceWorkers: 'block',
    reducedMotion: 'reduce', colorScheme: scheme, viewport: { width, height: 900 },
  })
  const page = await context.newPage()
  page.on('pageerror', error => test.errors.push(error.message))
  page.setDefaultTimeout(5000)
  await context.route('**/*', route => serve(route, test))
  const count = page.getByLabel('整卡数量')
  const submit = page.getByRole('button', { name: '创建并启动' })
  const official = page.getByRole('link', { name: '在 Coder 中创建' })
  const name = page.getByLabel('工作区名称')
  const memory = page.getByLabel('内存（GiB）')
  const stop = page.getByLabel('自动停止', { exact: true })
  const refresh = page.getByRole('button', { name: '刷新余量' })
  const summary = label => page.locator('dt').filter({ hasText: label }).locator('..').locator('dd').innerText()
  const refreshWith = async free => {
    test.free = free
    const response = page.waitForResponse(origin + platform + '/gpu-types')
    await refresh.click()
    await response
  }
  const inspect = async state => {
    await checkChinese(page)
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), state)
    await page.screenshot({ path: path.join(output, `gpu-${state}-${width}-${scheme}.png`), fullPage: true })
  }
  try {
    const initial = responses(test)['/workspace-images'].items[0]
    const query = new URLSearchParams({
      pool: initial.pool, template: initial.template_slug,
      environment: initial.environment, revision: initial.template_version_id,
    })
    await page.goto(origin + '/lab/workspaces/new?' + query)
    await name.fill('model-bench')
    await memory.fill('6')
    await count.selectOption('2')
    assert.equal(await stop.inputValue(), '2')
    assert.equal(await official.count(), 0)
    assert(await submit.isEnabled())
    await inspect('timer')
    await stop.selectOption('0')
    assert.match(await official.getAttribute('href'), /gpu_count=2/)
    assert(await submit.isEnabled())
    await inspect('two')

    const image = page.getByLabel('基础环境')
    await image.selectOption({ label: '备用 PyTorch' })
    await page.waitForURL(origin + '/lab/workspaces/new?pool=gpu-standard')
    await refreshWith(test.free)
    await page.locator('a[href^="/templates/lab-gpu-other/"]').waitFor()
    assert.match(await official.getAttribute('href'), /^\/templates\/lab-gpu-other\/workspace\?.*gpu_count=2/)
    assert.equal(await submit.count(), 0)
    await image.selectOption({ label: 'GPU · PyTorch' })
    assert.match(await official.getAttribute('href'), /^\/templates\/lab-gpu-t4\/workspace\?.*gpu_count=2/)
    assert(await submit.isEnabled())

    await refreshWith(1)
    await page.getByText(/当前最多可选 1 张/).waitFor()
    assert.equal(await count.inputValue(), '2')
    assert(await submit.isDisabled())
    assert.equal(await official.count(), 0)
    assert.equal(await summary('GPU 剩余额度'), '2 张')
    assert.equal(await summary('本次可选 GPU'), '1 张')
    await inspect('one')
    await refreshWith(2)
    await official.waitFor()
    assert.match(await official.getAttribute('href'), /gpu_count=2/)

    await stop.selectOption('1')
    await refreshWith(null)
    await page.getByText('暂时无法确认显卡余量。').waitFor()
    assert.equal(await summary('本次可选 GPU'), '待确认')
    assert(await submit.isDisabled())
    assert.equal(await count.inputValue(), '2')
    await refreshWith(0)
    await page.getByRole('link', { name: '提交排队任务' }).waitFor()
    assert.equal(await summary('本次可选 GPU'), '0 张')
    assert.equal(await count.inputValue(), '2')
    assert(await submit.isDisabled())
    await inspect('busy')
    await refreshWith(1)
    await page.getByText(/当前最多可选 1 张/).waitFor()
    await count.selectOption('1')
    assert(await submit.isEnabled())

    test.authorized = false
    await refreshWith(2)
    const apply = page.getByRole('link', { name: '申请 1 张 GPU', exact: true })
    await apply.waitFor()
    assert.equal(await submit.count(), 0)
    await apply.click()
    await page.getByRole('heading', { name: '申请额外 GPU' }).waitFor()
    test.authorized = true
    await page.goBack()
    await name.waitFor()
    assert.equal(await name.inputValue(), 'model-bench')
    assert.equal(await memory.inputValue(), '6')
    assert.equal(await stop.inputValue(), '1')
    await verifyReturn(page, test, inspect, refreshWith)
    assert.deepEqual(test.errors, [])
    console.log('PASS linked image overridden, GPU capacity, both creation paths, pending request, resume, removed image, owner change, no writes', width, scheme)
  } catch (error) {
    console.error(test.errors)
    await inspect('error')
    throw error
  } finally {
    await context.close()
  }
}

async function main() {
  assert(fs.existsSync(path.join(dist, 'index.html')))
  fs.mkdirSync(output, { recursive: true, mode: 0o700 })
  const browser = await launchPreview()
  try {
    for (const width of [1360, 768, 390, 320]) {
      for (const scheme of ['light', 'dark']) await verify(browser, width, scheme)
    }
  } finally {
    await browser.close()
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
