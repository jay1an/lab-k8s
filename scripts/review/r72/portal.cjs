// Read-only checks for the certified single-host training environment. The
// R59 session rejects all write requests and never submits these examples.
const assert = require('node:assert/strict')
const fs = require('node:fs')

let example
function register(routes, pages, revision) {
  if (pages?.some(key => key === 'ddpform' || key === 'ddpresult')) {
    assert.match(revision, /^(HEAD|[0-9a-f]{40})$/)
    example = require('node:child_process').execFileSync('git', ['show', revision + ':web/lab-portal/src/examples/train_ddp.py'])
  }
  if (pages?.includes('ddpform')) routes.ddpform = 'training/new'
  if (pages?.includes('ddpresult')) {
    const record = JSON.parse(fs.readFileSync('target/r72/trial.json', 'utf8'))
    const { last, tasks, revoked, clean, deleted } = record
    assert(revoked && clean && deleted && /^[a-f0-9-]{36}$/.test(last) && tasks[last] === 'ok')
    routes.ddpresult = 'training/' + last
  }
}

const field = (page, name) => page.getByLabel(name, { exact:true })
const button = (page, name) => page.getByRole('button', { name, exact:true })

async function selected(page) {
  await field(page, '多卡启动方式').waitFor()
  assert.equal(await field(page, '多卡启动方式').inputValue(), 'torchrun')
  assert.equal(await field(page, '显卡型号').inputValue(), 'tesla-t4-16gb')
  assert.equal(await button(page, '2 张').getAttribute('aria-pressed'), 'true')
  const env = await page.locator('.task-environment').innerText()
  assert.match(env, /PyTorch 2\.7\.1 · CUDA 12\.8/)
  assert.match(env, /cuDNN 9\.7\.1/)
  assert.match(env, /Tesla T4 · 每张可见 15 GiB/)
  const link = page.getByRole('link', {name:'下载双卡示例'})
  const code = decodeURIComponent((await link.getAttribute('href')).split(',')[1])
  assert.equal(code, example.toString())
}

async function configure(page) {
  assert.equal(await button(page, '1 张').getAttribute('aria-pressed'), 'true')
  await field(page, '项目目录位置').selectOption('exchange')
  await field(page, '项目目录').fill('projects/vision')
  await field(page, '运行命令').fill('train_ddp.py')
  await field(page, '显卡型号').selectOption('tesla-t4-16gb')
  await button(page, '2 张').click()
  assert.equal(await field(page, '多卡启动方式').inputValue(), '')
  await field(page, '多卡启动方式').selectOption('torchrun')
  await selected(page)
  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', {name:'下载双卡示例'}).click()])
  try {
    assert.equal(file.suggestedFilename(), 'train_ddp.py')
    assert(fs.readFileSync(await file.path()).equals(example))
  } finally {
    await file.delete()
  }
}

async function checkResult(page) {
  const env = await page.locator('.task-runtime').innerText()
  assert.match(env, /PyTorch 2\.7\.1\+cu128/)
  assert.match(env, /CUDA 12\.8/)
  assert.match(env, /驱动 580\.178\.04/)
  const main = await page.locator('main').innerText()
  assert.match(main, /运行节点\s*lab-t4-0[12]/)
  assert.match(main, /Tesla T4 × 2/)
  assert.match(main, /torchrun --nproc-per-node=2 train.py/)
}

async function replay(page) {
  const command = await page.locator('.task-command code').textContent()
  await page.getByRole('link', {name:'再次运行', exact:true}).click()
  await selected(page)
  assert.equal(await field(page, '项目目录位置').inputValue(), 'exchange')
  assert.equal(await field(page, '数据目录位置').inputValue(), 'project')
  await button(page, '1 张').click()
  assert.equal(await field(page, '多卡启动方式').count(), 0)
  await field(page, '运行命令').fill(command)
  await selected(page)
  assert.equal(await field(page, '运行命令').inputValue(), command.replace(/^torchrun --nproc-per-node=2 /, ''))
}

module.exports = {register, configure, checkResult, replay}
