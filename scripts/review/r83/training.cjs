// Production bundle, two synthetic users/sizes, no cluster or Cloud traffic.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const { launchPreview } = require('../local/browser/launch.cjs')
const { fixture, portalPage } = require('../local/browser/portal.cjs')

const [dist, out] = process.argv.slice(2)
const gpu = 'tesla-t4-16gb'
const t4 = {
  gpu_type_id: gpu, gpu_tier: 'standard', environment: 'pytorch-2.7.1-cu128', product: 'Tesla T4',
  nominal_memory_gib: 16, visible_memory_mib: 15360, max_cards: 2, total: 4, available: 3, max_free_on_node: 2,
  python: '3.13.18', pytorch: '2.7.1+cu128', cuda: '12.8', cudnn: '9.7.1',
  compute_capability: '7.5', image_digest: 'sha256:' + 'a'.repeat(64),
}

async function run(browser, width, scheme, cards) {
  const me = fixture('me/me-basic')
  me.subject.username = 'student-' + cards
  me.subject.display_name = '林晓雨'
  me.grants = []
  me.usage.limits.gpu_standard = me.usage.effective.gpu_standard = cards
  let posted
  const id = crypto.randomUUID()
  const now = new Date().toISOString()
  const ddp = cards === 2
  const respond = (method, key, req) => {
    if (method === 'GET') {
      const json = {
        '/api/v2/workspaces': { workspaces: [], count: 0 }, '/workspace-images': { items: [] },
        '/me': me, '/requests': { items: [] }, '/workspaces': { items: [], next_cursor: null },
        '/me/storage-access': { projects: true, cloud_exchange: false, exchange_bytes: 0, datasets: true, models: true },
        '/training/capabilities': { enabled: true, gpu_type: gpu, gpu_count: 1, max_active: 1, max_minutes: 1440,
          examples: ['linear'], profiles: [t4], launchers: ['python', 'torchrun'] },
        '/training/jobs': { items: posted ? [posted] : [], next_cursor: null },
        ['/training/jobs/' + id]: posted,
      }[key]
      if (json) return { json }
    }
    if (method === 'POST' && key === '/training/jobs') {
      assert.equal(posted, undefined)
      const spec = req.postDataJSON()
      assert.equal(req.headers()['x-lab-csrf'], me.csrf_token)
      assert.match(req.headers()['idempotency-key'], /^[0-9a-f-]{36}$/)
      assert.deepEqual(spec, { project_source: 'example', project: 'linear', script: ddp ? 'train_ddp.py' : 'train.py',
        args: [], gpu_count: cards, launcher: ddp ? 'torchrun' : 'python', minutes: 5, cpu: 1, memory_gib: 2,
        environment: t4.environment, gpu_tier: 'standard' })
      posted = { id, spec, status: 'succeeded', output: 'LabRuns/' + id, log_tail: 'epoch 20/20  loss=0.000001',
        created_at: now, updated_at: now, finished_at: now, started_at: now, exit_code: 0 }
      return { status: 201, json: posted }
    }
  }
  const { page, open, capture, close, errors } = await portalPage(browser, { dist, out, width, scheme, respond })
  try {
    const button = name => page.getByRole('button', { name, exact: true })
    await open('/training')
    await page.getByRole('link', { name: '用示例跑第一次训练' }).click()
    await button('提交示例任务').waitFor()
    assert.equal(posted, undefined)
    await button('双卡 DDP').click()
    if (!ddp) {
      await page.getByRole('link', { name: '申请 2 张 GPU' }).waitFor()
      assert.equal(await button('提交示例任务').count(), 0)
      await button('单卡').click()
    }
    await capture('example')
    assert.equal(posted, undefined)
    await button('提交示例任务').click()
    const link = page.getByRole('link', { name: '在网盘查看结果' })
    await link.waitFor()
    const href = new URL(await link.getAttribute('href'))
    assert.equal(href.origin, 'https://cloud.lab.apple1ab.site')
    const redirect = new URL(href.searchParams.get('redirectUrl'), href)
    assert.equal(redirect.searchParams.get('dir'), '/训练结果/' + id)
    await capture('result')
    await page.getByRole('link', { name: '再次运行' }).click()
    await button('提交示例任务').waitFor()
    assert.equal(await button(ddp ? '双卡 DDP' : '单卡').getAttribute('aria-pressed'), 'true')
    await button('返回我的项目').click()
    const project = page.getByLabel('项目目录', { exact: true })
    assert.equal(await project.inputValue(), '')
    assert.equal(await page.getByLabel('最长运行时间（分钟）').inputValue(), '60')
    await project.fill('projects/图像分类')
    await button('试用示例').click()
    await button('返回我的项目').click()
    assert.equal(await project.inputValue(), 'projects/图像分类')
    await capture('project')
    console.log('PASS sample, normal quota, one submit, private result link and rerun', width, scheme)
  } catch (error) {
    console.error(errors)
    throw error
  } finally {
    await close()
  }
}

async function main() {
  fs.mkdirSync(out, { recursive: true, mode: 0o700 })
  const browser = await launchPreview()
  try {
    await run(browser, 1360, 'light', 2)
    await run(browser, 390, 'dark', 1)
  } finally {
    await browser.close()
  }
}

main().catch(error => { console.error(error); process.exitCode = 1 })
