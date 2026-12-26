/** Read the signed-in administrator's actual service options and pilot outcome.
 * The calling browser blocks account submissions and uses no saved credentials.
 */
const assert = require('node:assert/strict')
const accountDialog = require('../r77/form.cjs')

module.exports = async function readback(page) {
  await accountDialog(page, { requireAdvisor: true })
  await page.getByLabel('按账号状态筛选').selectOption('suspended')
  await page.getByLabel('搜索姓名或用户名').fill('r79qa-')
  await page.getByRole('button', { name: '搜索', exact: true }).click()
  const row = page.locator('a.member-row').filter({ hasText: /r79qa-[a-f0-9]{10}/ })
  await row.getByText('已毕业', { exact: true }).waitFor()
  assert.equal(await row.count(), 1)
  await row.getByText('资料已保留', { exact: true }).waitFor()
  await row.click()
  await page
    .getByRole('region', { name: '学生权限' })
    .getByText(/统一登录、工作区和网盘访问已关闭/)
    .waitFor()
  await page.locator('.member-title').getByText('已毕业', { exact: true }).waitFor()
  assert(!(await page.locator('.member-id summary').innerText()).includes('GPU'))
  assert.equal(await page.getByRole('button', { name: /管理权限|重置密码|保存额度|毕业停用/ }).count(), 0)
  console.log('PASS retained test student, no reset or quota changes after graduation')
}
