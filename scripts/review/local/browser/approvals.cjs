// Both people use the same isolated Policy, Resources and PostgreSQL. Only
// Coder identity and hardware observations come from local fixtures.
const assert = require('node:assert/strict')

async function submit(page, suffix, status, submit) {
  const result = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith(suffix))
  await submit.click()
  const response = await result
  assert.equal(response.status(), status, suffix)
  return response.json()
}

async function approvals(browser, { open, inspect, origin }) {
  const student = await open(browser, 'trainer', 390)
  const go = path => student.goto(origin + '/lab' + path)
  const pool = '/requests/new?pool=gpu-standard'
  const job = pool + '&for=training&cards=2&minutes=125'
  const request = async (reason, scope) => {
    await go(pool)
    if (scope === 'training') {
      // Begin with an existing interactive request. It must be possible to
      // request a separate run without guessing a URL or creating a task first.
      await student.getByRole('link', { name: '查看申请' }).waitFor()
      await student.getByRole('button', { name: /GPU 任务.*单次训练/ }).click()
      await student.getByLabel('显卡总数').fill('2')
      await student.getByLabel('运行时长（分钟）').fill('125')
    }
    const field = student.getByLabel(/申请用途/)
    await field.fill(reason)
    const button = student.getByRole('button', { name: '提交申请' })
    await inspect(student, 'request-' + scope)
    const row = await submit(student, '/requests', 201, button)
    assert.equal(row.gpu_scope, scope)
    await student.getByRole('heading', { name: '申请已提交' }).waitFor()
    return row
  }

  const work = await request('调试训练脚本', 'tier_extra')
  const run = await request('双卡训练计算示例', 'training')
  assert.notEqual(work.id, run.id)
  assert.equal(run.duration_seconds, 7500)
  assert.equal(run.spec.gpu_standard, 2)
  for (const [url, id] of [[job, run.id], [pool, work.id]]) {
    await go(url)
    const link = student.getByRole('link', { name: '查看申请' })
    await link.waitFor()
    assert.equal(await link.getAttribute('href'), '/lab/requests/' + id)
  }

  const admin = await open(browser, 'admin', 1360)
  await admin.goto(origin + '/lab/admin/approvals')
  const applications = admin.locator('article')
  await applications.filter({ hasText: work.reason }).first().waitFor()
  const row = applications.filter({ hasText: run.reason })
  await row.getByRole('button', { name: '审批' }).click()
  const decision = admin.getByRole('dialog')
  assert.equal(await decision.getByLabel(/批准 GPU 卡数/).inputValue(), '2')
  assert.equal(await decision.getByLabel(/单次运行上限/).inputValue(), '125')
  await decision.getByLabel(/批准 GPU 卡数/).fill('1')
  await decision.getByLabel(/单次运行上限/).fill('5')
  await decision.getByLabel(/决定说明/).fill('先验证单卡运行')
  await inspect(admin, 'approve-shorter')
  const approved = await submit(admin, '/requests/' + run.id + '/approve', 200,
    decision.getByRole('button', { name: '批准并签发授权' }))
  assert.equal(approved.grant.run_seconds, 300)
  assert.equal(approved.grant.spec.max_spec.gpu_standard, 1)
  await decision.waitFor({ state: 'hidden' })

  await go('/requests/' + run.id)
  const main = student.locator('main')
  await main.getByRole('heading', { name: '单次训练 · 1 张标准 GPU' }).waitFor()
  await main.getByText('部分批准', { exact: true }).waitFor()
  await main.getByText('单次训练 · 2 张标准 GPU', { exact: true }).waitFor()
  await main.getByText('5 分钟', { exact: true }).waitFor()
  await main.getByText('2 小时 5 分钟', { exact: true }).waitFor()
  await inspect(student, 'approval-receipt')
  await main.getByRole('link', { name: '新建 GPU 任务' }).click()
  const minutes = main.getByLabel('最长运行时间（分钟）')
  assert.equal(await minutes.inputValue(), '5')
  await main.getByLabel('项目目录').fill('projects/图像训练')
  await main.getByRole('button', { name: '用单次授权提交' }).click()
  const dialog = student.getByRole('dialog')
  await dialog.getByText(/已批准 1 张 GPU，最长 5 分钟/).waitFor()
  await dialog.getByRole('button', { name: '返回编辑' }).click()
  await revokeRunning({ admin, student, main, inspect, origin, grant: approved.grant })
  await go('/requests/' + work.id)
  await student.getByRole('button', { name: '撤回申请' }).click()
  const cancel = student.getByRole('dialog')
  await cancel.getByLabel(/撤回说明/).fill('已不需要工作区加卡')
  const withdrawn = await submit(student, '/requests/' + work.id + '/cancel', 200,
    cancel.getByRole('button', { name: '撤回申请' }))
  assert.equal(withdrawn.status, 'CANCELLED')
  await main.getByText('已撤回', { exact: true }).waitFor()
  await inspect(student, 'withdraw-workspace')
  console.log('PASS two requests, partial job approval and independent workspace withdrawal in Chromium')
}

async function revokeRunning({ admin, student, main, inspect, origin, grant }) {
  // The student can start a run between opening and confirming the dialog.
  await admin.goto(origin + '/lab/admin/grants')
  await admin.getByRole('button', { name: '全部', exact: true }).click()
  const tabs = admin.getByRole('group', { name: '按状态筛选授权' })
  const lines = () => tabs.getByRole('button').evaluateAll(items => new Set(items.map(item => item.offsetTop)).size)
  assert.equal(await lines(), 1)
  const row = admin.locator('article').filter({ hasText: grant.id })
  const show = row.getByRole('button', { name: '撤销', exact: true })
  await show.click()
  const dialog = admin.getByRole('dialog')
  await dialog.getByLabel(/撤销原因/).fill('重复申请')
  const revoke = dialog.getByRole('button', { name: '撤销授权' })
  assert(await revoke.isEnabled())

  await main.getByRole('button', { name: '用单次授权提交' }).click()
  const job = await submit(student, '/training/jobs', 201,
    student.getByRole('dialog').getByRole('button', { name: '确认提交' }))
  assert.equal(job.spec.training_grant_id, grant.id)
  await main.getByText('正在启动', { exact: true }).first().waitFor()
  await admin.bringToFront()
  await admin.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await dialog.getByText(/授权状态已变更/).waitFor()
  assert(await revoke.isDisabled())
  await inspect(admin, 'grant-changed')
  await dialog.getByRole('button', { name:'取消' }).click()

  for (const width of [320, 390]) {
    await admin.setViewportSize({ width, height: 844 })
    assert.equal(await lines(), 2, 'mobile grant tabs')
    await inspect(admin, 'grant-list-' + width)
  }
  await show.click()
  await dialog.getByText(/这次训练将停止/).waitFor()
  await dialog.getByLabel(/撤销原因/).fill('学生申请提前结束')
  await inspect(admin, 'stop-training')
  const ended = await submit(admin, '/admin/grants/' + grant.id + '/revoke', 200,
    dialog.getByRole('button', { name:'停止训练并撤销' }))
  assert.equal(ended.state, 'REVOKED')
  assert.equal(ended.active_training_id, job.id)
  await dialog.waitFor({ state:'hidden' })
  console.log('PASS initial revocation disabled, exact training stop confirmed in Chromium')
}

module.exports = { approvals }
