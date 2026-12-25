// Read-only smoke test, with all account submissions blocked by the browser.
const assert = require('node:assert/strict')

module.exports = async function accountDialog(page) {
  await page.getByRole('button',{name:'新建账号', exact:true}).click()
  const modal=page.getByRole('dialog',{name:'新建账号'})
  await modal.waitFor()
  assert.equal(await modal.locator('input[type=email]').count(),0)
  assert(!/邮箱|电子邮件|\bemail\b/i.test(await modal.innerText()))
  assert(await modal.getByRole('radio',{name:'学生'}).isChecked())
  assert.equal(await modal.locator('input[type=password]').inputValue(),'')
  assert.equal(await modal.getByLabel('账号',{exact:true}).inputValue(),'')
  assert.equal(await modal.locator('.member-options select option').count(),3)
  await modal.getByRole('radio',{name:'老师'}).check()
  assert.equal(await modal.locator('select').count(),0)
  assert(await modal.evaluate(node=>node.scrollWidth<=node.clientWidth+1))
  await modal.getByRole('button',{name:'取消'}).click()
  await modal.waitFor({state:'hidden'})
  console.log('PASS admin account form, no email field, teacher without quota, no submission')
}
