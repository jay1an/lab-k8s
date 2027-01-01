// Use the public production bundle and intercept every request.
const assert = require('node:assert/strict')
const { launchPreview } = require('./launch.cjs')
const { portalPage } = require('./portal.cjs')
const { setup } = require('./student.cjs')
const { checkResumeRetry } = require('./resume-retry.cjs')
const { t4 } = require('./training-profile.cjs')
const [dist, out] = process.argv.slice(2)

// Jobs that retired before dispatch have no GPU placement, exit code or start time.
function beforeDispatch(spec, status, reason, fileState) {
  const id = crypto.randomUUID()
  const now = new Date().toISOString()
  return {
    id, spec, status, reason, created_at: now, updated_at: now, finished_at: now,
    output: 'LabRuns/' + id, can_resume: false, file_state: fileState, log_tail: '',
  }
}

async function check(browser, width, scheme) {
  const { job, values, respond: student } = setup()
  const original = crypto.randomUUID()
  Object.assign(job, {
    status: 'cancelled', reason: 'user_cancelled', can_resume: true,
    placement: { ...t4, node: 'lab-t4-01', observed_at: job.created_at, confirmed: true, driver: '580.178.04' },
    spec: { ...job.spec, training_grant_id: original, input: '图像样本', input_source: 'datasets', args: ['--epochs', '90'] },
  })
  delete job.exit_code
  values['/training/capabilities'].resume = true
  const jobs = values['/training/jobs'].items
  const id = crypto.randomUUID()
  let child
  const respond = async (method, key, request) => {
    if (method === 'GET') {
      const detail = jobs.find(item => key === '/training/jobs/' + item.id)
      if (detail) return { json: detail }
    }
    if (method === 'POST' && key === '/training/jobs') {
      const spec = request.postDataJSON()
      assert.equal(child, undefined)
      assert.equal(spec.training_grant_id, undefined)
      assert.deepEqual(spec.resume, { job_id: job.id, path: 'outputs/训练/last.ckpt', argument: '--ckpt_path' })
      assert.equal(spec.input_source, 'datasets')
      assert.equal(spec.input, job.spec.input)
      assert.equal(spec.gpu_type_id, t4.gpu_type_id)
      assert.deepEqual(spec.args, job.spec.args)
      assert.ok(request.headers()['idempotency-key'])
      child = { ...job, id, spec, status: 'succeeded', exit_code: 0, reason: '', log_tail: '已恢复第 48 轮，从第 49 轮继续',
        output: 'LabRuns/' + id, checkpoint: { path: spec.resume.path, bytes: 6553520, sha256: 'c'.repeat(64) } }
      jobs.unshift(child)
      return { status: 201, json: child }
    }
    return student(method, key)
  }
  const { page, open, capture, close } = await portalPage(browser, { dist, out, width, scheme, respond })
  try {
    await open('/training')
    const link = page.getByRole('link', { name: /^继续训练/ })
    await link.waitFor()
    const links = await page.locator('.task-file-links a').evaluateAll(anchors => anchors.map(a => {
      const range = document.createRange()
      range.selectNodeContents([...a.childNodes].find(n => n.nodeType === Node.TEXT_NODE))
      return range.getClientRects().length
    }))
    assert.deepEqual(links, [1, 1, 1])
    if (width <= 560) {
      const gap = await page.locator('.task-stamp').evaluate(stamp =>
        stamp.lastElementChild.getBoundingClientRect().left - stamp.firstElementChild.getBoundingClientRect().right)
      assert.ok(gap >= 8)
    }
    await capture('resume-history')
    await link.click()
    await page.getByRole('button', { name: '自动查找' }).waitFor()
    await page.getByRole('link', { name: '查看原文件' }).waitFor()
    await capture('resume-auto')
    await page.getByRole('button', { name: '指定路径' }).click()
    const path = page.getByLabel('断点路径', { exact: true })
    await path.fill('../other/last.ckpt')
    const submit = page.getByRole('button', { name: '提交续训任务' })
    await submit.click()
    await page.getByText('请填写原任务项目内的断点路径', { exact: false }).waitFor()
    await path.fill('outputs/checkpoint-19/model-00001-of-00002.safetensors')
    const useFolder = page.getByRole('button', { name: '使用完整目录' })
    await useFolder.waitFor()
    assert.ok(await submit.isDisabled())
    await capture('resume-component')
    await useFolder.click()
    assert.equal(await path.inputValue(), 'outputs/checkpoint-19')
    assert.ok(await submit.isEnabled())
    await path.fill('outputs/训练/last.ckpt')
    await page.getByLabel('脚本接收方式', { exact: true }).selectOption('--ckpt_path')
    assert.equal(child, undefined)
    await capture('resume-file')
    await submit.click()
    await page.waitForURL('**/training/' + id)
    await page.getByText('已恢复第 48 轮', { exact: false }).waitFor()
    await page.getByRole('button', { name: '复制基础命令' }).waitFor()
    await capture('resume-result')
    assert.equal(await page.getByRole('link', { name: '原任务' }).getAttribute('href'), '/lab/training/' + job.id)
    await page.getByRole('link', { name: '再次运行' }).click()
    await page.getByRole('heading', { name: '新建 GPU 任务' }).waitFor()
    assert.equal(await page.getByText('训练断点').count(), 0)
    // The same assertion runs on a real rejected submission. Exercise it
    // against both error variants before publishing changes to the wording.
    for (const failure of ['checkpoint_missing', 'checkpoint_invalid']) {
      const rejected = beforeDispatch(child.spec, 'failed', failure)
      jobs.unshift(rejected)
      await open('/training/' + rejected.id)
      await checkResumeRetry(page, job.id, failure)
    }
    job.file_state = 'in_use'
    await open('/training/' + job.id)
    await page.getByText(/续训正在使用这个目录/).waitFor()
    assert.equal(await page.getByText('整理文件').count(), 0)
    assert.equal(await page.getByText('继续训练').count(), 0)
    await page.getByText('在网盘查看结果').waitFor()
    await capture('resume-protected')
    delete job.file_state
    const fourCards = {
      ...job.spec, training_grant_id: crypto.randomUUID(), script: 'train_fsdp.py',
      launcher: 'torchrun', node_count: 2, gpu_count: 4, cpu: 4, memory_gib: 16,
    }
    const prepared = beforeDispatch(fourCards, 'cancelled', 'user_cancelled', 'prepared')
    jobs.unshift(prepared)
    await open('/training')
    const row = page.locator('.task-line').filter({ hasText: 'train_fsdp.py' })
    await row.getByText(/torchrun/).waitFor()
    assert.equal(await row.getByText(/DDP|查看结果|继续训练/).count(), 0)
    await row.getByText('整理文件').click()
    await page.getByText('复制查看命令').waitFor()
    await page.getByText('~/LabRuns/' + prepared.id + '/', { exact: true }).waitFor()
    await page.getByText('准备阶段已将项目副本写入个人盘。').waitFor()
    await page.getByText('4 核 · 16 GiB').waitFor()
    const unavailable = page.getByText(/在网盘查看结果|运行节点|计划节点|退出码|DDP/)
    assert.equal(await unavailable.count(), 0)
    await capture('resume-prepared')

    const possible = beforeDispatch(job.spec, 'failed', 'storage_error', 'possible')
    jobs.unshift(possible)
    await open('/training/' + possible.id)
    await page.getByText('准备中断，目录中可能留有文件。').waitFor()
    await page.getByRole('button', { name: '整理文件' }).click()
    await page.getByText('复制查看命令').waitFor()
    await page.getByText('~/LabRuns/' + possible.id + '/', { exact: true }).waitFor()
    assert.equal(await unavailable.count(), 0)
    assert.equal(await page.getByText(/继续训练|准备阶段已将项目副本/).count(), 0)
    await capture('resume-possible')
    console.log('PASS historical resume, missing and incomplete retry, independent rerun, protected source, prepared and interrupted copies', width, scheme)
  } finally {
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    await check(browser, 1360, 'dark')
    await check(browser, 1024, 'light')
    await check(browser, 390, 'light')
    await check(browser, 320, 'dark')
  } finally {
    await browser.close()
  }
}
main().catch(e => {
  console.error(e)
  process.exitCode = 1
})
