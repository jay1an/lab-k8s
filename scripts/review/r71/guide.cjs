const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const { createHash } = require('node:crypto')
const fs = require('node:fs/promises')

// Compare the actual browser download with a pinned Git source, not a local edit.
// Do not submit a task, execute downloaded bytes or put the script in a workspace.
module.exports = async function checkGuide(page, revision) {
  assert.match(revision, /^(HEAD|[0-9a-f]{40})$/)
  const source = execFileSync('git', ['show', revision + ':web/lab-portal/src/examples/train.py'])
  const help = page.locator('main .help')
  const link = help.getByRole('link', { name: '下载 train.py' })
  await link.waitFor()
  const cloud = help.getByRole('button', { name: '从网盘提交' })
  await cloud.waitFor()
  assert.equal(await cloud.getAttribute('aria-pressed'), 'true')
  assert.equal(await link.locator('svg').evaluate(el => getComputedStyle(el).transform), 'none')
  await help.getByRole('button', { name: '从工作区提交' }).click()
  await help.getByText('lab train python train.py --epochs 20', { exact: true }).waitFor()
  await cloud.click()
  assert.equal(await help.locator('details[open]').count(), 1)
  assert.equal(await help.getByRole('link', { name: '新建 GPU 任务' }).getAttribute('href'), '/lab/training/new')
  assert.equal(await help.getByRole('button', { name: '复制代码' }).count(), 1)
  assert.equal(await link.getAttribute('download'), 'train.py')
  assert.equal(await link.getAttribute('href'), 'data:text/plain;charset=utf-8,' + encodeURIComponent(source.toString()))
  const [download] = await Promise.all([page.waitForEvent('download'), link.click()])
  try {
    assert.equal(download.suggestedFilename(), 'train.py')
    const body = await fs.readFile(await download.path())
    assert(body.equals(source), 'download differs from the committed source')
    console.log('PASS downloaded train.py', body.length, 'bytes', createHash('sha256').update(body).digest('hex'))
  } finally {
    await download.delete()
  }
}
