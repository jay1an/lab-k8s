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
  const me = require('../../../web/lab-portal/src/fixtures/me/me-basic.json')
  const type = {
    type_id: gpu, product_name: 'Tesla T4', tier: 'standard', vendor: 'NVIDIA',
    whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: test.free !== null,
    total: 4, available: test.free, max_single_node: test.free === null ? null : Math.min(test.free, 2),
    memory_bytes: 16 * 2 ** 30, visible_memory_bytes: 15 * 2 ** 30,
  }
  return {
    '/me': me,
    '/me/storage-access': { datasets: true, models: true, exchange_bytes: 0 },
    '/training/capabilities': { enabled: true, gpu_count: 1, gpu_type: gpu, max_active: 1, max_minutes: 1440 },
    '/me/gpu-authorizations': {
      items: [], account_limit_cards: 2, account_used_cards: 0, account_remaining_cards: 2,
      pools: { 'gpu-standard': { base_cards: 2, remaining_cards: 2, account_limit_cards: 2,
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
    }] },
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

async function verify(browser, width, scheme) {
  const test = { free: 4, errors: [] }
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
    await page.goto(origin + '/lab/workspaces/new?pool=gpu-standard')
    await name.fill('model-bench')
    await memory.fill('6')
    await count.selectOption('2')
    assert.match(await official.getAttribute('href'), /gpu_count=2/)
    assert(await submit.isEnabled())
    await inspect('two')

    const image = page.getByLabel('基础环境')
    await image.selectOption({ label: '备用 PyTorch' })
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
    assert.equal(await name.inputValue(), 'model-bench')
    assert.equal(await memory.inputValue(), '6')
    assert.equal(await stop.inputValue(), '1')
    assert.deepEqual(test.errors, [])
    console.log('PASS changing GPU capacity, both creation paths, preserved fields, no writes', width, scheme)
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
