const assert = require('node:assert/strict')
const fs = require('node:fs')
const { openPapers } = require('./paper-login.cjs')

async function verifyExports(browser, fixture, screenshot) {
  const context = await browser.newContext({ viewport: { width: 1360, height: 840 }, serviceWorkers: 'block' })
  const page = await context.newPage()
  const requests = []
  const failures = []
  page.on('pageerror', error => failures.push(error.name))
  await context.route('**/*', route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin !== fixture.base) return route.abort()
    if (request.method() === 'POST' && url.pathname.endsWith('/api/v2/exports')) requests.push(request.postDataJSON())
    return route.continue()
  })
  try {
    await openPapers(page, fixture.base, 'admin', fixture.admin)
    const root = page.locator('#lab-papers-r46')
    const search = root.locator('#lp-search')
    const selected = root.getByRole('checkbox', { name: '选择 训练数据对模型结果的影响' })
    const notice = root.locator('.lp-export-status')
    const link = notice.getByRole('link', { name: '下载导出文件' })
    async function action(name) {
      await root.locator('.lp-export-menu summary').click()
      await root.getByRole('button', { name, exact: true }).click()
    }
    async function download(type, ext) {
      await notice.filter({ hasText: type + ' · 1 篇 · 已生成' }).waitFor()
      const [transfer] = await Promise.all([page.waitForEvent('download'), link.click()])
      assert.ok(transfer.suggestedFilename().endsWith(ext), 'download filename lost extension')
      assert.ok(fs.statSync(await transfer.path()).size > 0)
    }
    await selected.waitFor()
    assert.ok(await root.locator('.lp-item').count() >= 2)
    await root.locator('#lp-filter-button').click()
    await root.getByRole('combobox', { name: '发表年份' }).selectOption('2024')
    assert.equal(await root.locator('.lp-item').count(), 1)
    assert.match(await root.locator('.lp-item').innerText(), /2024/)
    await search.fill('模型结果')
    assert.equal(await root.locator('.lp-item').count(), 1)
    await action('导出台账')
    await download('论文台账', '.xlsx')
    assert.equal(requests[0].items.length, 1)
    assert.ok(Number.isInteger(requests[0].items[0].revision))
    await selected.check()
    await search.fill('无匹配记录')
    await action('批量资料包')
    await root.getByRole('alert').filter({ hasText: '当前筛选没有' }).waitFor()
    assert.equal(requests.length, 1, 'empty result started another export')
    await search.fill('')
    await action('批量资料包')
    await download('资料包', '.zip')
    assert.deepEqual(requests, [
      { type: 'ledger', items: requests[0].items },
      { type: 'bundle', items: requests[0].items },
    ])
    await screenshot(page, 'administrator', 1360)
    await page.setViewportSize({ width: 375, height: 812 })
    await screenshot(page, 'administrator', 375)
    await notice.getByRole('button', { name: '关闭' }).click()
    await notice.waitFor({ state: 'detached' })
    assert.deepEqual(failures, [])
    console.log('PASS Cloud admin filtered sheet and selected archive ZIP, no widened scope, desktop and mobile')
  } finally {
    await context.close()
  }
}

module.exports = { verifyExports }
