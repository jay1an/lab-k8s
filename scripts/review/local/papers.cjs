// Screenshot and exercise the same local PHP app used by paper_flow.py.
const assert = require('node:assert/strict')
const { openPapers } = require('./browser/paper-login.cjs')
const fs = require('node:fs')
const path = require('node:path')
const { launchPreview, checkChinese } = require('./browser/launch.cjs')

const output = process.argv[2]
const fixture = JSON.parse(fs.readFileSync(0, 'utf8'))
assert.match(fixture.base, /^http:\/\/127\.0\.0\.1:\d+$/)

async function screenshot(page, step, width) {
  await page.evaluate(() => document.fonts.ready)
  const overflowing = await page.evaluate(() => {
    const candidates = [document.documentElement, ...document.querySelectorAll(
      '#lab-papers-r46, .lp-detail, .lp-dialog-body, .lp-dialog-footer, .lp-dialog-actions, dialog[open]',
    )]
    return candidates.filter(el => el.clientWidth && el.scrollWidth > el.clientWidth + 1)
      .map(el => el.tagName + '.' + el.className)
  })
  await page.screenshot({ path: path.join(output, 'papers-' + step + '-' + width + '.png') })
  assert.deepEqual(overflowing, [], 'horizontal overflow in ' + step + ' at ' + width + ': ' + overflowing)
}

async function checkLabels(page, selector, count) {
  const pairs = await page.locator(selector + ' > div').evaluateAll(items => items.map(item => {
    const label = item.querySelector('dt').getBoundingClientRect()
    const value = item.querySelector('dd').getBoundingClientRect()
    return label.width > 0 && Math.abs(label.left - value.left) <= 1 && label.bottom <= value.top + 1
  }))
  assert.ok(pairs.length === count && pairs.every(Boolean), 'label alignment in ' + selector + ' at ' + page.viewportSize().width)
}

async function createDestination(page, dialog, width) {
  await dialog.getByRole('button', { name: /论文正文/, pressed: true }).waitFor()
  const dataField = dialog.locator('#lp-missing-data')
  assert.equal(await dataField.isVisible(), false)
  await dialog.locator('.lp-reasons summary').click()
  await dataField.fill('理论研究，无实验数据')
  await dialog.getByRole('button', { name: '新建目录', exact: true }).click()
  await dialog.getByLabel('目录名').fill('第一轮实验')
  await screenshot(page, 'folder', width)
  await dialog.getByRole('button', { name: '创建', exact: true }).click()
  await dialog.getByRole('heading', { name: '上传论文材料' }).waitFor()
  assert.equal(await dialog.locator('select[name=folder]').inputValue(), '01-论文材料/第一轮实验')
  assert.equal(await dialog.locator('#lp-missing-data').inputValue(), '理论研究，无实验数据')
}

async function moveAttachment(page, dialog, width, attachment) {
  const folder = dialog.locator('.lp-file-dir').filter({ hasText: '第一轮实验' })
  const document = dialog.locator('.lp-file-row:not(.lp-file-dir)').filter({ hasText: attachment })
  await document.getByText('第一轮实验/' + attachment, { exact: true }).waitFor()
  await screenshot(page, 'contents', width)
  await folder.getByRole('button', { name: '移动或重命名' }).click()
  await dialog.getByLabel('目录名').fill('投稿初稿')
  await dialog.getByRole('button', { name: '保存', exact: true }).click()
  await document.getByText('投稿初稿/' + attachment, { exact: true }).waitFor()
  await dialog.locator('.lp-file-dir').filter({ hasText: '投稿初稿' })
    .getByRole('button', { name: '删除', exact: true }).click()
  await dialog.getByRole('button', { name: '删除', exact: true }).click()
  await dialog.getByRole('alert').filter({ hasText: '目录中还有材料' }).waitFor()
  await dialog.getByRole('button', { name: '取消', exact: true }).click()
  await document.getByRole('button', { name: '移动或重命名' }).click()
  assert.equal(await dialog.getByLabel('文件名').inputValue(), attachment)
  await screenshot(page, 'move', width)
  await dialog.locator('select[name=folder]').selectOption('01-论文材料')
  await dialog.getByRole('button', { name: '保存', exact: true }).click()
  await document.getByText(attachment, { exact: true }).waitFor()

  const empty = dialog.locator('.lp-file-dir').filter({ hasText: '投稿初稿' })
  await empty.getByRole('button', { name: '删除', exact: true }).click()
  await dialog.getByRole('button', { name: '取消', exact: true }).click()
  await empty.getByRole('button', { name: '删除', exact: true }).click()
  await dialog.getByRole('button', { name: '删除', exact: true }).click()
  await dialog.getByRole('heading', { name: '上传论文材料' }).waitFor()
  assert.equal(await empty.count(), 0)
  assert.equal(await dialog.locator('#lp-missing-data').inputValue(), '理论研究，无实验数据')
}

async function visit(browser, width, colorScheme) {
  const mobile = width < 600
  const context = await browser.newContext({
    viewport: { width, height: width === 320 ? 640 : 865 }, hasTouch: mobile,
    isMobile: mobile, colorScheme, serviceWorkers: 'block',
  })
  await context.route('**/*', route => {
    const url = new URL(route.request().url())
    return url.origin === fixture.base ? route.continue() : route.abort()
  })
  const page = await context.newPage()
  const failures = []
  page.on('pageerror', e => failures.push([e.name, e.message.slice(0,140)]))
  const assets = new Map()
  page.on('response', response => {
    const url = new URL(response.url())
    if (url.pathname.includes('/lab_papers/js/')) {
      assets.set(url.pathname.split('/').pop(),url.search)
      if (!response.ok()) failures.push([url.pathname, response.status()])
    }
  })
  page.setDefaultTimeout(18000)
  try {
    await openPapers(page, fixture.base, 'student', fixture.password)
    const heading = page.getByRole('heading', { name: '论文归档' })
    await heading.or(page.getByText('论文归档暂时无法加载', {exact:false})).first().waitFor()
    assert.ok(await heading.isVisible(), 'paper modules failed to load')
    assert.ok(assets.has('workspace.js') && assets.has('uploads.js'))
    assert.equal(new Set(assets.values()).size, 1, 'module cache key drift')
    assert.match(assets.get('workspace.js'), /^\?v=[0-9a-f]{20}$/)
    await checkChinese(page)
    await page.locator('.lp-item').filter({ hasText: '训练数据对模型结果的影响' }).click()
    await page.locator('.lp-detail .lp-chip-state[data-phase="archived"]').waitFor()
    await screenshot(page, 'archived', width)
    await checkLabels(page, '.lp-meta-grid', 7)

    await page.getByRole('button', { name: '新建论文' }).click()
    const dialog = page.locator('dialog[open]')
    const titles = {320:'多源传感数据的状态识别',390:'面向边缘计算的轻量化模型研究',1360:'深度学习实验的可复现性研究'}
    const previous = await page.locator('.lp-item').filter({hasText: titles[width]}).count()
    const title = previous ? titles[width] + '（' + (previous+1) + '）' : titles[width]
    await dialog.locator('textarea[name=title]').fill(title)
    await screenshot(page, 'create', width)
    assert.equal(await dialog.locator('[name=year]').count(), 0, 'publication year must come from the date')
    if (width === 390) {
      await dialog.locator('[name=publicationStatus]').selectOption('published')
      await dialog.locator('input[name=publishedAt]').fill('2024-02-29')
      await dialog.getByRole('button', { name: '保存草稿' }).click()
      await dialog.locator('.lp-save-status[data-state=saved]').waitFor()
      assert.equal(await dialog.locator('input[name=publishedAt]').inputValue(), '2024-02-29')
      await dialog.locator('[name=publicationStatus]').selectOption('planned')
      assert.equal(await dialog.locator('input[name=publishedAt]').count(), 0)
    }
    await dialog.getByRole('button', { name: '保存草稿' }).click()
    await dialog.locator('.lp-save-status[data-state=saved]').waitFor()
    await dialog.getByRole('button', { name: '下一步，上传材料' }).click()
    await dialog.getByRole('heading', { name: '上传论文材料' }).waitFor()
    await screenshot(page, 'upload', width)
    assert.ok(await dialog.locator('.lp-upload-buttons').evaluate(row => {
      const bottom = row.closest('.lp-dialog-body').getBoundingClientRect().bottom
      return row.getBoundingClientRect().bottom <= bottom
    }), 'all file sources reachable above the footer')
    await createDestination(page, dialog, width)
    const chooser = page.waitForEvent('filechooser')
    await dialog.getByRole('button', { name: '选择文件', exact: true }).click()
    const attachment = '会议论文初稿.txt'
    await (await chooser).setFiles({ name: attachment, mimeType: 'text/plain', buffer: Buffer.from(title) })
    await dialog.locator('.lp-files li', { hasText: attachment }).last().waitFor()
    await moveAttachment(page, dialog, width, attachment)
    await require('./browser/paper-categories.cjs').verifyMaterials(page, fixture, dialog, width, screenshot)
    await dialog.getByRole('button', { name: '下一步，核对材料' }).click()
    await dialog.getByRole('heading', { name: '确认送审' }).waitFor()
    await screenshot(page, 'confirm', width)
    await checkLabels(page, '.lp-confirm-meta', 2)
    await dialog.getByText(/可撤回修改.*只读/).waitFor()
    await dialog.getByRole('button', { name: '提交审核', exact: true }).click()
    await page.locator('.lp-detail .lp-chip-state[data-phase="review"]').waitFor()
    await page.getByRole('button', { name: '撤回并编辑', exact: true }).click()
    await dialog.getByText(/回到草稿.*附件.*保留/).waitFor()
    await screenshot(page, 'withdraw', width)
    await dialog.getByRole('button', { name: '确认撤回并编辑' }).click()
    await dialog.getByRole('heading', { name: '编辑论文' }).waitFor()
    assert.equal(await dialog.locator('textarea[name=title]').inputValue(), title)
    await page.reload({ waitUntil: 'domcontentloaded' })
    const item = page.locator('.lp-item').filter({ hasText: title })
    await item.filter({ hasText: '草稿' }).click()
    assert.doesNotMatch(await item.innerText(), /2024/, 'planned paper retained a publication year')
    await page.locator('.lp-detail .lp-files li', { hasText: attachment }).last().waitFor()
    assert.doesNotMatch(await page.locator('.lp-meta-grid').innerText(), /2024-02-29/, 'planned paper retained a date')
    if (width === 1360) {
      await require('./browser/paper-year.cjs').verifyYear(page, title)
      await require('./browser/paper-resume.cjs').verifyResume(browser, page, title)
    }
    console.log('PASS Nextcloud student ' + width + ' ' + colorScheme + ', aligned fields, folder, move, draft, submit, withdraw and reload')
    assert.deepEqual(failures, [])
  } catch (error) {
    console.error('Paper page', width, 'modules', assets.size, 'errors', JSON.stringify(failures).replaceAll(fixture.password, '[hidden]'))
    throw error
  } finally {
    await context.close()
  }
}

async function main() {
  const browser = await launchPreview({ loopback: true })
  try {
    for (const [width, theme] of [[320, 'light'], [390, 'dark'], [1360, 'light']]) {
      await visit(browser, width, theme)
    }
    if (fixture.admin) await require('./browser/paper-exports.cjs').verifyExports(browser, fixture, screenshot)
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(error.name, String(error.message).replaceAll(fixture.password, '[hidden]').replaceAll(fixture.admin || fixture.password, '[hidden]'))
  process.exitCode = 1
})
