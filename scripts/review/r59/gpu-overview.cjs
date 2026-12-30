// Authenticated, read-only checks. Never emit usernames or the contents of a bill.
const assert = require('node:assert/strict')

module.exports = async function gpuOverview(page, verificationUser) {
  assert(verificationUser)
  const panel = page.locator('main .gpu-dashboard')
  await panel.locator('.gpu-device').first().waitFor()
  await panel.getByText('模拟记账', { exact: true }).waitFor()
  await panel.getByRole('button', { name: '仅学生' }).click()
  const search = panel.getByRole('searchbox', { name: '搜索姓名或账号' })
  await search.fill(verificationUser)
  // Older QA accounts can have an empty display name. The username is
  // then the primary link, with no separator before the verification tag.
  const account = panel.locator('.gpu-person').filter({
    has: page.getByRole('button', { name: '查看 ' + verificationUser + ' 的积分明细', exact: true }),
  })
  await account.getByText(/(^|· )验收($| ·)/).waitFor()
  await account.getByRole('button').click()
  const modal = page.getByRole('dialog')
  await modal.locator('.credit-summary').waitFor()
  assert.equal(await modal.getByText('本月追加').count(), 0)
  await modal.getByRole('button', { name: '完成' }).click()
  const exclude = panel.getByLabel('排除验收账号')
  await exclude.check()
  await account.waitFor({ state: 'detached' })
  await search.clear()
  await exclude.uncheck()
  await panel.getByRole('button', { name: '全部账号' }).click()
  await panel.locator('.gpu-person').first().waitFor()
}
