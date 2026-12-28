// Run a personal project with a single-use grant. The only endpoint here is
// the intercepted portalPage fixture, including the delayed cancellation.
const assert = require('node:assert/strict')
const { launchPreview } = require('./launch.cjs')
const { portalPage } = require('./portal.cjs')
const { setup } = require('./student.cjs')
const { t4 } = require('./training-profile.cjs')
const [dist, out] = process.argv.slice(2)

function scenario() {
  const student = setup()
  const { me, job, values } = student
  const grant = {
    id: crypto.randomUUID(),
    subject_id: me.subject.coder_user_id,
    state: 'ACTIVE',
    uses_consumed: 0,
    valid_from: new Date(Date.now() - 60_000).toISOString(),
    valid_until: new Date(Date.now() + 900_000).toISOString(),
    run_seconds: 7200,
    spec: {
      pool: 'gpu-standard',
      gpu_scope: 'training',
      max_uses: 1,
      max_concurrent: 1,
      max_spec: { gpu_standard: 1, gpu_premium: 0 },
    },
  }
  me.grants = [grant]
  me.training_allowance = { standard_cards: 0, max_minutes: 0 }
  values['/training/jobs'].items = []
  const detail = '/training/jobs/' + job.id
  const stats = { submitted: 0, cancelled: 0, reads: 0 }
  async function respond(method, key, request) {
    if (method === 'GET') {
      if (key === detail && stats.cancelled) stats.reads++
      return student.respond(method, key)
    }
    assert.equal(method, 'POST')
    assert.equal(request.headers()['x-lab-csrf'], me.csrf_token)
    assert.match(request.headers()['idempotency-key'], /^[0-9a-f-]{36}$/)
    if (key === '/training/jobs') {
      const spec = request.postDataJSON()
      assert.deepEqual(spec, {
        project: 'projects/水稻识别',
        script: 'classify.py',
        args: ['--epochs', '8'],
        requirements: false,
        cpu: 1,
        memory_gib: 2,
        minutes: 25,
        gpu_count: 1,
        gpu_tier: 'standard',
        launcher: 'python',
        environment: t4.environment,
        training_grant_id: grant.id,
      })
      assert.equal(++stats.submitted, 1)
      values[detail] = {
        id: job.id,
        spec,
        created_at: job.created_at,
        updated_at: job.updated_at,
        status: 'running',
        started_at: job.started_at,
        output: job.output,
        log_tail: 'epoch 1/8',
      }
      values['/training/jobs'].items = [values[detail]]
      return { status: 201, json: values[detail] }
    }
    assert.equal(key, detail + '/cancel')
    assert.equal(++stats.cancelled, 1)
    // Keep returning an older GET until the test inspects the controls.
    return { json: { ...values[detail], status: 'stopping', reason: 'user_cancelled' } }
  }
  function finish() {
    Object.assign(values[detail], {
      status: 'cancelled',
      reason: 'user_cancelled',
      finished_at: new Date().toISOString(),
    })
  }
  return { stats, respond, finish, grant }
}

async function check(browser, width, scheme) {
  const { stats, respond, finish, grant } = scenario()
  const { page, open, capture, close, errors } = await portalPage(browser, { dist, out, width, scheme, respond })
  const button = (name) => page.getByRole('button', { name, exact: true })
  const refresh = () => page.evaluate(() => window.dispatchEvent(new Event('lab-portal:refresh')))
  try {
    await open('/training/new')
    const project = page.getByLabel('项目目录', { exact: true })
    const command = page.getByLabel('运行命令', { exact: true })
    const minutes = page.getByLabel('最长运行时间（分钟）')
    await project.fill('projects/水稻识别')
    await command.fill('python classify.py --epochs 8')
    await minutes.fill('25')
    await button('试用示例').click()
    await button('用单次授权运行示例').waitFor()
    await button('返回我的项目').click()
    assert.equal(await project.inputValue(), 'projects/水稻识别')
    assert.equal(await command.inputValue(), 'python classify.py --epochs 8')
    assert.equal(await minutes.inputValue(), '25')
    await button('用单次授权提交').click()
    await button('确认提交').waitFor()
    grant.run_seconds = 5400
    await refresh()
    await page.getByText('任务条件已变化，请返回后重新确认。').waitFor()
    assert.equal(await button('确认提交').count(), 0)
    await button('返回编辑').click()
    await button('用单次授权提交').click()
    await button('确认提交').waitFor()
    const dialog = page.getByRole('dialog')
    assert.equal(await dialog.locator('code').textContent(), 'python classify.py --epochs 8')
    assert.match(await dialog.innerText(), /PyTorch 2\.7\.1 · CUDA 12\.8/)
    assert.ok(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
    await capture('task-approval')
    assert.equal(stats.submitted, 0)
    await button('确认提交').click()
    await button('取消任务').click()
    assert.equal(stats.cancelled, 0)
    await button('确认取消').click()
    await page.getByText('已收到取消请求，正在释放资源。').waitFor()
    const path = '/training/jobs/' + page.url().split('/').at(-1)
    await Promise.all([
      page.waitForResponse((r) => r.request().method() === 'GET' && r.url().endsWith(path)),
      refresh(),
    ])
    assert.ok(stats.reads > 0)
    assert.ok(await button('取消任务').isDisabled())
    await capture('task-stopping')
    finish()
    await refresh()
    await page.getByText('你取消了这次任务。').waitFor()
    assert.equal(await button('取消任务').count(), 0)
    assert.equal(stats.cancelled, 1)
    assert.equal(stats.submitted, 1)
    const saved = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
    assert.doesNotMatch(saved, /水稻识别|classify\.py|epoch 1/)
    console.log('PASS personal draft, refreshed approval, one submission, stale GET, cancellation', width, scheme)
  } catch (e) {
    console.error(errors)
    throw e
  } finally {
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    await check(browser, 390, 'dark')
    await check(browser, 1360, 'light')
  } finally {
    await browser.close()
  }
}

main().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
