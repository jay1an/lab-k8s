const assert = require('node:assert/strict')

// Editing the only publication for a given year must not change what a filter means.
async function verifyYear(page, title) {
  const dialog = page.locator('dialog[open]')
  const year = page.getByRole('combobox', { name: '发表年份' })
  async function edit(status) {
    await page.getByRole('button', { name: '继续编辑并提交' }).click()
    await dialog.locator('[name=publicationStatus]').selectOption(status)
    if (status === 'published') await dialog.locator('[name=publishedAt]').fill('2020-03-04')
    const refreshed = page.waitForResponse(r =>
      new URL(r.url()).pathname.endsWith('/api/v2/papers') && r.request().method() === 'GET')
    await dialog.getByRole('button', { name: '保存草稿' }).click()
    await dialog.locator('.lp-save-status[data-state=saved]').waitFor()
    assert.equal((await refreshed).status(), 200)
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
    await dialog.waitFor({ state: 'hidden' })
  }

  await edit('published')
  await page.locator('#lp-filter-button').click()
  await year.selectOption('2020')
  assert.equal(await page.locator('.lp-item').count(), 1)
  assert.ok((await page.locator('.lp-item').innerText()).includes(title))
  await edit('planned')
  await page.locator('.lp-no-match').waitFor()
  assert.equal(await year.inputValue(), '2020')
  await page.locator('.lp-no-match').getByRole('button', { name: '查看全部' }).click()
  assert.doesNotMatch(await page.locator('.lp-item').filter({ hasText: title }).innerText(), /2020/)
  console.log('PASS editing the last publication in a year keeps the empty filter explicit')
}

module.exports = { verifyYear }
