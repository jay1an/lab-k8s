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
  await panel.getByRole('link', { name: '历史趋势' }).click()
  const plot = panel.getByRole('group', { name: '利用率与分配率' })
  await plot.waitFor()
  for (const [grain, count] of [
    ['按小时', 24],
    ['按周', 12],
    ['按月', 12],
    ['按天', 14],
  ]) {
    const switcher = panel.getByRole('button', { name: grain, exact: true })
    await switcher.click()
    await panel.getByRole('button', { name: grain, pressed: true, exact: true }).waitFor()
    assert.equal(await plot.getByRole('button').count(), count)
    assert.equal(
      await plot
        .locator('.gpu-gridline span')
        .evaluateAll((labels) => labels.some((label) => label.getBoundingClientRect().height > 24)),
      false,
    )
  }
  const selector = panel.getByLabel('明细时段')
  // Drill down over 14 days, including when a new day has no samples yet.
  if ((await selector.locator('option').count()) > 1) {
    await selector.selectOption({ index: 1 })
    await panel.getByRole('button', { name: /取消选择/ }).click()
    await panel.getByText('选择时段查看占卡明细').waitFor()
  } else {
    await plot.locator('.gpu-blank').filter({ hasText: /等待首次采样|暂无有效采样/ }).waitFor()
  }
  await panel.getByRole('link', { name: '实况与积分' }).click()
  await panel.locator('.gpu-device').first().waitFor()
}
