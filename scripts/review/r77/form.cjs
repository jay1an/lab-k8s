// Read-only smoke test, with all account submissions blocked by the browser.
const assert = require('node:assert/strict')

const { gpu_choices: choices } = require('../../../services/lab-policy/internal/model/student_access.json')

function key(choice) {
  return choice.training ?? String(choice.gpus)
}

module.exports = async function accountDialog(page, { requireAdvisor = false } = {}) {
  await page.getByRole('button', { name: '新建账号', exact: true }).click()
  const form = page.getByRole('dialog', { name: '新建账号' })
  const gpu = form.getByRole('combobox', { name: 'GPU 权限', exact: true })
  const mentor = form.getByRole('combobox', { name: '指导老师', exact: true })
  const disk = form.getByLabel('实验盘', { exact: true })
  const projects = form.getByLabel('网盘项目目录', { exact: true })
  const account = form.getByLabel('账号', { exact: true })
  await gpu.waitFor()
  assert(await account.evaluate((node) => document.activeElement === node))
  assert.equal(await form.locator('input[type=email]').count(), 0)
  assert(!/邮箱|电子邮件|\bemail\b/i.test(await form.innerText()))
  assert(await form.getByRole('radio', { name: '学生' }).isChecked())
  assert.equal(await form.locator('input[type=password]').inputValue(), '')
  assert.equal(await account.inputValue(), '')
  const templates = form.getByLabel('资源模板', {exact:true})
  assert.deepEqual(await templates.locator(':scope > option').evaluateAll(nodes => nodes.map(n => n.value)),
    ['starter','research','none'])
  const starter = choices.find((choice) => choice.default_for === 'starter')
  assert.equal(await gpu.inputValue(), key(starter))
  assert.deepEqual(
    await gpu.locator('option').evaluateAll((opts) => opts.map((o) => o.value)),
    choices.map(key),
  )
  assert.match(await gpu.locator('option:checked').innerText(), /独立训练/)
  await gpu.selectOption('approval')
  assert.match(await gpu.locator('option:checked').innerText(), /按次申请/)
  await gpu.selectOption('2')
  assert.match(await gpu.locator('option:checked').innerText(), /工作区与训练共用/)
  assert(!(await disk.isChecked()) && !(await projects.isChecked()))
  await projects.check()
  assert(!(await disk.isChecked()) && (await projects.isChecked()))
  await disk.check()
  assert((await disk.isChecked()) && (await projects.isChecked()))
  assert((await form.innerText()).includes('10 GiB'))
  const count = (await mentor.locator('option').count()) - 1
  if (requireAdvisor) assert(count > 0)
  if (count > 0) {
    assert(await mentor.isEnabled())
    await mentor.selectOption({ index: 1 })
    assert.equal(await form.locator('.student-mentors button').count(), 1)
  }
  await disk.uncheck()
  assert(await projects.isChecked())
  await projects.uncheck()
  await disk.check()
  assert((await disk.isChecked()) && !(await projects.isChecked()))
  await form.getByRole('radio', { name: '老师' }).check()
  assert.equal(await form.locator('select').count(), 0)
  assert(await form.evaluate((node) => node.scrollWidth <= node.clientWidth + 1))
  await form.getByRole('button', { name: '取消' }).click()
  await form.waitFor({ state: 'hidden' })
  console.log(
    'PASS live administrator, independent training, shared cards, disk, projects and advisors',
    count,
    'no submission',
  )
}
