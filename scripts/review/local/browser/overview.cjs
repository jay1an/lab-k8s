// Starter students have training access without an interactive GPU quota.
// Exercise the actual bundle with synthetic identities and delayed responses.
const assert = require('node:assert/strict')
const { launchPreview } = require('./launch.cjs')
const { navigation } = require('./navigation.cjs')
const { storage } = require('./storage.cjs')
const { fixture, portalPage } = require('./portal.cjs')
const { gpu, t4 } = require('./training-profile.cjs')
const [dist, out] = process.argv.slice(2)

function setup() {
  const me = fixture('me/me-basic')
  Object.assign(me.subject, { username: 'linxy', display_name: '林晓雨', academic_role: 'student' })
  me.training_allowance = { standard_cards: 1, max_minutes: 480 }
  const now = new Date().toISOString()
  me.home.disk_usage = { used_bytes: 2 ** 31, observed_at: now, status: 'fresh' }
  const id = crypto.randomUUID()
  const spec = { project: 'projects/图像识别', script: 'train.py',
    args: [], gpu_count: 1, launcher: 'python', minutes: 60, cpu: 1, memory_gib: 2,
    environment: t4.environment, gpu_tier: 'standard' }
  const job = { id, spec, status: 'succeeded', output: 'LabRuns/' + id, created_at: now, updated_at: now,
    started_at: now, finished_at: now, exit_code: 0 }
  const drive = { projects: true, cloud_exchange: true, exchange_bytes: 10 * 2 ** 30, datasets: true, models: true }
  const values = {
    '/api/v2/workspaces': { workspaces: [], count: 0 },
    '/workspaces': { items: [], next_cursor: null },
    '/requests': { items: [], next_cursor: null },
    '/workspace-images': { items: [] },
    '/me': me, '/me/storage-access': drive,
    '/training/jobs': { items: [job], next_cursor: null },
    '/training/capabilities': { enabled: true, gpu_type: gpu, gpu_count: 1, max_active: 1, max_minutes: 1440,
      examples: ['linear'], profiles: [t4], launchers: ['python', 'torchrun'] },
    '/gpu-types': { items: [], tiers: { standard: { capacity_known: true, total: 4, available: 3 } } },
    '/me/gpu-authorizations': { items: [], pools: { 'gpu-standard': { base_cards: 0, remaining_cards: 0 } } },
  }
  const control = { mode: 'normal' }
  const release = Promise.withResolvers()
  async function respond(method, key) {
    if (method !== 'GET' || !Object.hasOwn(values, key)) return
    if (key === '/me/storage-access') {
      if (control.mode === 'offline') return { status: 503, json: { code: 'UNAVAILABLE' } }
      if (control.mode === 'delay') {
        await release.promise
      }
    }
    return { json: values[key] }
  }
  return { me, job, drive, values, control, release, respond }
}

async function gpuWait(data, { open, page, capture }) {
  const owner = data.me.subject.coder_user_id
  const id = crypto.randomUUID()
  const version = crypto.randomUUID()
  const name = 'vision-dev'
  data.me.usage.usage.workspaces = 1
  data.me.usage.usage.cpu_millicores = 2000
  data.me.usage.usage.memory_bytes = 8 * 2 ** 30
  data.values['/gpu-types'].tiers.standard.available = 0
  const build = {
    workspace_id: id, workspace_owner_id: owner, workspace_name: name, id: crypto.randomUUID(),
    template_version_id: version, status: 'running', transition: 'start', job: { status: 'succeeded' },
  }
  data.values['/api/v2/workspaces'] = { count: 1, workspaces: [{
    id, owner_id: owner, name, latest_build: build, template_id: crypto.randomUUID(),
    template_name: 'lab-gpu-t4', template_active_version_id: version, automatic_updates: 'never',
  }] }
  const row = {
    id, owner_id: owner, owner_name: 'linxy', name, status: 'running', agent_status: 'connected',
    spec: { cpu_millicores: 2000, memory_bytes: 8 * 2 ** 30 }, base_gpu_cards: 1,
    observed_at: new Date().toISOString(), coder_url: 'https://coder.lab.apple1ab.site/@linxy/' + name,
    gpu_release_suggested: true,
  }
  data.values['/workspaces'] = { items: [row], next_cursor: null }
  data.values['/workspaces/' + id + '/connections'] = { workspace_id: id, workspace_status: 'running',
    items: [{ kind: 'terminal', status: 'ready', access_mode: 'direct', href: row.coder_url + '/terminal' }] }
  const dismiss = page.getByRole('button', { name: '关闭显卡排队提醒' })
  await open('/')
  await dismiss.waitFor()
  await capture('notice')
  await dismiss.click()
  await open('/workspaces')
  await page.getByText(name, { exact: true }).waitFor()
  assert.equal(await dismiss.count(), 0)
  build.id = crypto.randomUUID()
  await open('/workspaces')
  await dismiss.waitFor()
  await capture('notice-list')
  build.deadline = new Date(Date.now() + 900_000).toISOString()
  await open('/workspaces')
  await page.getByText(/分钟后停止/).waitFor()
  assert.equal(await dismiss.count(), 0)
  delete build.deadline
  delete row.gpu_release_suggested
  await open('/workspaces')
  await page.getByText(name, { exact: true }).waitFor()
  assert.equal(await dismiss.count(), 0)
  console.log('PASS quiet GPU notice, dismiss per build, expiry first and previous API')
}

async function requests({ page, open, capture, data }) {
  const owner = data.me.subject.coder_user_id
  const row = {
    id: crypto.randomUUID(), subject_id: owner, status: 'PENDING',
    pool: 'gpu-standard', gpu_scope: 'training', duration_seconds: 7500,
    reason: '私人项目说明', spec: { gpu_standard: 2, gpu_premium: 0 },
  }
  const extra = { ...row, id: crypto.randomUUID(), gpu_scope: 'tier_extra' }
  const main = page.getByRole('main')
  const queue = main.getByRole('region', { name: '资源申请进度' })
  const refresh = () => main.getByRole('button', { name: '刷新', exact: true }).click()
  data.values['/requests'].items = [row, extra, { ...row, status: 'CANCELLED' }]
  await refresh()
  const task = queue.getByRole('link', { name: /单次训练.*2 张.*2 小时 5 分钟/ })
  await task.waitFor()
  assert.equal(await task.getAttribute('href'), '/lab/requests/' + row.id)
  assert.equal(await queue.getByRole('link', { name: /工作区加卡/ }).getAttribute('href'),
    '/lab/requests/' + extra.id)
  assert.equal(await queue.getByRole('link').count(), 2)
  assert.equal(await main.getByRole('link', { name: '申请 GPU' }).count(), 0)
  await main.getByRole('link', { name: '准备任务' }).waitFor()
  assert(!(await main.innerText()).includes(row.reason))
  await main.getByText('审批中', { exact:true }).waitFor()
  assert.equal(await main.getByText('试用训练示例').count(), 0)
  await capture('pending')
  await main.getByRole('link',{name:'准备任务'}).click()
  const view = main.getByRole('link',{name:'查看训练申请'})
  await view.waitFor()
  assert.equal(await view.getAttribute('href'), '/lab/requests/' + row.id)
  assert.equal(await view.getAttribute('target'),'_blank')
  await main.getByText('申请待审批 · 2 张 GPU · 2 小时 5 分钟').waitFor()
  assert.equal(await main.getByRole('link',{name:'申请 GPU'}).count(),0)
  assert(!(await main.innerText()).includes(row.reason))
  await capture('pending-form')
  await main.getByLabel('项目目录').fill('projects/图像识别')
  await main.getByLabel('运行命令').fill('python run.py')
  await main.getByRole('button', { name:'按申请填写' }).click()
  assert.equal(await main.getByRole('button', { name:'2 张' }).getAttribute('aria-pressed'), 'true')
  assert.equal(await main.getByLabel('最长运行时间（分钟）').inputValue(), '125')
  assert.equal(await main.getByLabel('项目目录').inputValue(), 'projects/图像识别')
  assert.equal(await main.getByLabel('运行命令').inputValue(), 'python run.py')
  assert.equal(await main.getByRole('button', {name:'提交任务'}).count(),0)
  assert.equal(await main.getByRole('button', {name:'按申请填写'}).count(),0)
  await capture('prefilled')
  await open('/')
  await task.waitFor()
  const stranger = { ...row, subject_id: crypto.randomUUID(), id: crypto.randomUUID() }
  data.values['/requests'].items = [stranger]
  await refresh()
  await main.getByText('暂时无法查看申请进度').waitFor()
  assert.equal(await queue.count(), 0)
  data.values['/requests'].items = []
  await refresh()
  await main.getByText('暂时无法查看申请进度').waitFor({ state:'hidden' })

  // The dashboard shows actionable counts. It does not give an administrator
  // a link for deciding their own request or disclose a third party's reason.
  data.me.subject.is_admin = true
  data.values['/admin/requests'] = { items: [stranger, row, { ...stranger, status: 'APPROVED' }] }
  await open('/')
  const admin = queue.getByRole('link', { name: /1 条资源申请待审批/ })
  await admin.waitFor()
  assert.equal(await admin.getAttribute('href'), '/lab/admin/approvals')
  assert.equal(await queue.getByRole('link').count(), 2)
  assert(!(await main.innerText()).includes(row.reason))
  await capture('inbox')
  data.values['/admin/requests'] = { items: [stranger], next_cursor: 'more' }
  await refresh()
  await main.getByText('有待审批的资源申请').waitFor()
  data.me.subject.is_admin = false
  delete data.values['/admin/requests']
  await open('/')
  await main.getByRole('link', { name: '申请 GPU', exact: true }).waitFor()
  assert.equal(await queue.count(), 0)
}

async function check(browser, width, scheme) {
  const data = setup()
  const { page, open, capture, close } = await portalPage(browser, { dist, out, width, scheme, respond: data.respond })
  const results = page.getByRole('link', { name: /在网盘查看结果/ })
  const main = page.getByRole('main')
  const refresh = () => main.getByRole('button', { name: '刷新', exact: true }).click()
  try {
    await open('/')
    await results.waitFor()
    const href = new URL(await results.getAttribute('href'))
    assert.equal(href.origin, 'https://cloud.lab.apple1ab.site')
    assert.ok(decodeURIComponent(href.searchParams.get('redirectUrl')).includes('/训练结果/' + data.job.id))
    const text = await main.innerText()
    assert.match(text, /单次训练\s*1\s*张\s*·\s*8 小时/)
    assert.match(text, /GPU 工作区\s*需申请/)
    assert.doesNotMatch(text, /0 张\s*\/\s*0 张/)
    await capture('starter')
    await navigation(page, { capture, projects: true })

    await main.getByRole('link', { name: '全部任务' }).click()
    await main.getByRole('region', { name: '最近任务' }).waitFor()
    await results.waitFor()
    assert.equal(await results.getAttribute('href'), href.href)
    await capture('recent')

    data.control.mode = 'offline'
    await open('/')
    await main.getByText('已完成', { exact: true }).waitFor()
    assert.equal(await results.count(), 0)
    data.control.mode = 'normal'
    await refresh()
    await results.waitFor()
    data.control.mode = 'offline'
    await refresh()
    await results.waitFor({ state: 'detached' })
    data.control.mode = 'delay'
    const delayed = page.waitForRequest(req => req.url().endsWith('/me/storage-access'))
    await refresh()
    await delayed
    assert.equal(await results.count(), 0)
    data.drive.projects = false
    data.control.mode = 'normal'
    data.release.resolve()
    await main.getByText('我的实验文件', { exact: true }).waitFor()
    assert.equal(await results.count(), 0)
    assert.equal(await main.getByText('我的项目', { exact: true }).count(), 0)
    await navigation(page, { projects: false })

    data.values['/training/jobs'].items = []
    data.me.training_allowance = { standard_cards: 0, max_minutes: 0 }
    await open('/')
    await main.getByRole('link', { name: '申请 GPU', exact: true }).waitFor()
    await main.getByText('按次申请').waitFor()
    assert.equal(await main.getByText('试用训练示例').count(), 0)
    await capture('approval')
    await main.getByRole('link', { name: '申请 GPU', exact:true }).click()
    const cards = main.getByLabel('显卡总数')
    await cards.fill('2')
    await main.getByLabel('运行时长（分钟）').fill('125')
    await main.getByLabel(/申请用途/).fill('双卡')
    await main.getByText('本次训练共 2 张 GPU · 2 小时 5 分钟').waitFor()
    await capture('request')
    await main.getByRole('button', {name:/工作区.*交互调试/}).click()
    await main.getByLabel(/申请用途/).fill('交互调试')
    await main.getByRole('button', {name:/GPU 任务.*单次训练/}).click()
    assert.equal(await cards.inputValue(),'2')
    assert.equal(await main.getByLabel(/申请用途/).inputValue(),'双卡')
    await open('/')
    await main.getByRole('link', { name: '申请 GPU', exact:true }).waitFor()
    await requests({page, open, capture, data})

    // A training-only grant cannot turn into permission to open a GPU workspace.
    const grant = {
      id: crypto.randomUUID(), subject_id: data.me.subject.coder_user_id, state: 'ACTIVE', uses_consumed: 0,
      valid_from: new Date(Date.now() - 60000).toISOString(),
      valid_until: new Date(Date.now() + 5 * 60000).toISOString(),
      spec: { pool: 'gpu-standard', gpu_scope: 'training', max_uses: 1, max_concurrent: 1,
        max_spec: { gpu_standard: 1, gpu_premium: 0, cpu_millicores: 0, memory_bytes: 0 } },
      run_seconds: 1800,
    }
    data.me.grants = [grant]
    await refresh()
    const create = main.getByRole('link', { name: '新建任务', exact: true })
    await create.waitFor()
    assert.match(await main.innerText(), /已批训练\s*1\s*张\s*·\s*30 分钟/)
    await main.getByText(/前开始/).waitFor()
    await main.getByText('需申请', { exact: true }).waitFor()
    assert.equal(await main.getByText('试用训练示例').count(), 0)
    await main.getByRole('link', { name: '填入任务 · 30 分钟' }).waitFor()
    await capture('approved')
    await create.click()
    const duration = page.getByLabel('最长运行时间（分钟）', { exact: true })
    await duration.waitFor()
    assert.equal(await duration.inputValue(), '30')
    await main.getByRole('button', { name: '试用示例' }).click()
    await main.getByRole('button', { name: '用单次授权运行示例' }).click()
    const review = page.getByRole('dialog', { name: '使用这次训练授权？' })
    await review.getByRole('button', { name: '确认提交' }).waitFor()
    assert.match(await review.innerText(), /示例训练.*5 分钟/s)
    await capture('review-use')
    await page.keyboard.press('Escape')
    await main.getByRole('button', { name: '返回我的项目' }).click()
    assert.equal(await duration.inputValue(), '30')
    await duration.fill('24')
    await page.evaluate(() => window.dispatchEvent(new Event('lab-portal:refresh')))
    await page.waitForLoadState('networkidle')
    assert.equal(await duration.inputValue(), '24')

    data.me.grants = []
    delete data.me.training_allowance
    data.me.usage.limits.gpu_standard = 2
    data.me.usage.effective.gpu_standard = 1
    data.me.usage.usage.gpu_standard = 1
    data.values['/me/gpu-authorizations'].pools['gpu-standard'] = { base_cards: 2, remaining_cards: 1 }
    await open('/')
    await main.getByText('共用额度剩余').waitFor()
    await main.getByRole('link', { name: /共用额度剩余\s*1\s*张/ }).waitFor()
    assert.doesNotMatch(await main.innerText(), /已批训练|前开始|按次申请/)
    await capture('shared')
    await gpuWait(data, { page, open, capture })
    console.log('PASS starter, result links, retry, revocation, approved duration and shared GPU', width, scheme)
  } finally {
    data.release.resolve()
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    for (const [width, scheme] of [[1360, 'light'], [390, 'dark'], [320, 'light']]) {
      await check(browser, width, scheme)
      await storage(browser, { dist, out, width, scheme }, setup())
    }
  } finally {
    await browser.close()
  }
}

main().catch(error => { console.error(error); process.exitCode = 1 })
