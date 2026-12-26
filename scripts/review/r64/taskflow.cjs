const assert = require('node:assert/strict')
const path = require('node:path')

// A change in system theme while a task remains open must recolor inherited
// text as well as panels. Log only computed colors, never commands or logs.
async function checkTheme(page, scheme) {
  await page.emulateMedia({ colorScheme: scheme })
  await page.waitForFunction((s) => document.documentElement.dataset.theme === s, scheme)
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)))),
  )
  const colors = await page.evaluate(() => {
    const style = (sel) => getComputedStyle(document.querySelector(sel))
    const fg = (sel) => style(sel).color
    return {
      label: style('html').getPropertyValue('--text').trim(),
      body: fg('body'),
      h1: fg('main h1'),
      dd: fg('.task-info dd'),
      code: fg('.task-command code'),
      bg: style('.task-sheet').backgroundColor,
    }
  })
  const rgb = (v) =>
    v
      .match(/\d+/g)
      .slice(0, 3)
      .map((n) => Number(n))
  const l = (v) =>
    rgb(v).reduce((a, ch, i) => {
      const t = ch / 255
      return a + (t <= 0.04045 ? t / 12.92 : ((t + 0.055) / 1.055) ** 2.4) * [0.2126, 0.7152, 0.0722][i]
    }, 0.05)
  for (const key of ['h1', 'dd', 'code']) {
    const ratio = l(colors[key]) / l(colors.bg)
    assert(Math.max(ratio, 1 / ratio) > 4.5, scheme + ' ' + key + ' ' + JSON.stringify(colors))
  }
}

function checkRequest(request, url) {
  return (
    request.method() === 'GET' && [...url.searchParams.keys()].every((key) => ['limit', 'cursor'].includes(key))
  )
}

// The QA identity has several pages of completed runs. Determine one older
// project from the rendered list instead of recording paths or arguments.
async function olderProject(page, rows) {
  await rows.first().waitFor()
  const ids = () => rows.evaluateAll((els) => els.map((el) => el.pathname))
  const projects = () => rows.locator('strong').allTextContents()
  const initial = await ids(),
    names = new Set(await projects())
  await page.getByRole('button', { name: '加载更早的任务' }).click()
  await rows.nth(initial.length).waitFor()
  const next = await ids()
  assert.equal(new Set(next).size, next.length)
  assert.deepEqual(next.slice(0, initial.length), initial)
  const index = (await projects()).findIndex((project) => !names.has(project))
  assert(index >= initial.length, 'QA needs another project on its second page')
  const wanted = await rows.nth(index).locator('strong').textContent()
  await page.reload({ waitUntil: 'domcontentloaded' })
  await rows.first().waitFor()
  assert.equal(await rows.count(), initial.length)
  console.log('PASS older tasks', initial.length, next.length)
  return { wanted, id: next[index] }
}

async function flow(page, { folder, width, dark }) {
  const rows = page.locator('.task-entry[href]')
  const { wanted, id } = await olderProject(page, rows)
  const filter = async (name, value) => {
    const select = page.locator('.task-select')
    if (await select.isVisible()) await select.selectOption(value)
    else await page.getByRole('group', { name: '任务状态' }).getByRole('button', { name, exact: true }).click()
  }
  const search = page.getByRole('searchbox', { name: '搜索任务' })
  let sent = 0,
    unexpected = false
  const observe = (request) => {
    const url = new URL(request.url())
    if (!url.pathname.endsWith('/training/jobs')) return
    sent++
    if (!checkRequest(request, url)) unexpected = true
  }
  page.on('request', observe)
  try {
    await search.fill(wanted)
    await page.locator('.task-entry[href="' + id + '"]').waitFor()
    assert(!unexpected && sent > 0 && sent <= 5)
    assert(!new URL(page.url()).search)
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  } finally {
    page.off('request', observe)
  }
  await search.clear()
  await filter('失败或超时', 'failed')
  await rows.first().waitFor()
  await filter('已完成', 'succeeded')
  const project = await rows.first().locator('strong').textContent()
  await search.fill('no-qa-task-expected')
  // A longer QA history may still have more than a hundred older jobs.
  await page
    .getByText('没有符合条件的任务', { exact: true })
    .or(page.getByRole('button', { name: '继续查找' }))
    .waitFor()
  assert.equal(await rows.count(), 0)
  await search.fill(project)
  const selected = await rows.first().getAttribute('href')
  await rows.first().click()
  await page.locator('.task-command code').waitFor()
  const primary = dark ? 'dark' : 'light',
    other = dark ? 'light' : 'dark'
  for (const scheme of [primary, other, primary]) await checkTheme(page, scheme)
  if (folder) await page.screenshot({ path: path.join(folder, 'jobdetail-' + width + '.png'), fullPage: true })
  if (await page.getByRole('button', { name: '用 CPU 查看', exact: true }).count())
    await require('../r65/resume.cjs').cancel(page, folder && path.join(folder, 'resume-' + width + '.png'))
  await page.locator('.task-back').click()
  await search.waitFor()
  assert((await search.inputValue()) === project, 'search lost on return')
  await page.waitForFunction((url) => document.activeElement?.getAttribute('href') === url, selected)
  assert.equal(await page.locator('.task-select').inputValue(), 'succeeded')
  assert(!new URL(page.url()).search)
  await page.getByRole('link', { name: '新建任务' }).click()
  await page.getByRole('button', { name: '复用参数' }).click()
  const dialog = page.getByRole('dialog', { name: '复用任务参数' })
  await dialog.waitFor()
  const row = dialog
    .locator('.task-recent button')
    .filter({
      hasNot: page.locator('strong', { hasText: /^(单卡|双卡)示例 · / }),
    })
    .first()
  await row.waitFor()
  assert(await dialog.evaluate((e) => e.scrollWidth <= e.clientWidth + 1))
  if (folder) await page.screenshot({ path: path.join(folder, 'reuse-' + width + '.png') })
  const name = await row.locator('strong').textContent(),
    command = await row.locator('.task-file > span').textContent()
  await row.click()
  await dialog.waitFor({ state: 'hidden' })
  assert(
    (await page.getByLabel('项目目录', { exact: true }).inputValue()) === name.replace(/^\/exchange\//, ''),
    'wrong project',
  )
  assert(
    (await page.getByLabel('运行命令', { exact: true }).inputValue()) ===
      command.replace(/^torchrun --nproc-per-node=\d+ /, ''),
    'wrong command',
  )
  assert.equal(new URL(page.url()).pathname, '/lab/training/new')
  console.log('PASS filter, search, detail, two theme switches and reuse without submission')
}
module.exports = { checkTheme, flow }
