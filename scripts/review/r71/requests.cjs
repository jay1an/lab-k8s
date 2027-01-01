// The QA browser blocks writes. Exercise both uses through the visible
// selector without creating an application or touching any pending record.
const assert = require('node:assert/strict')

module.exports = async function checkRequests(page) {
  const main = page.getByRole('main')
  const mode = main.getByRole('group', { name: '资源用途' })
  const workspace = mode.getByRole('button', { name: /工作区.*交互调试/ })
  const task = mode.getByRole('button', { name: /GPU 任务.*单次训练/ })
  await workspace.waitFor()
  assert.equal(await workspace.getAttribute('aria-pressed'), 'true')
  await task.click()
  const count = main.getByLabel('显卡总数')
  const minutes = main.getByLabel('运行时长（分钟）')
  await count.waitFor()
  if (await count.evaluate(el => el.tagName === 'SELECT')) {
    // The certified card counts need not be contiguous across topologies.
    const sizes = await count.locator('option:enabled').evaluateAll(rows => rows.map(r => r.value))
    assert(sizes.includes('2') && new Set(sizes).size === sizes.length)
    if (sizes.includes('4')) {
      await count.selectOption('4')
      await main.getByText(/^本次训练共 4 张 GPU ·/).waitFor()
    }
    await count.selectOption('2')
  } else {
    await count.fill('2')
  }
  await minutes.fill('125')
  await main.getByText('本次训练共 2 张 GPU · 2 小时 5 分钟', { exact:true }).waitFor()
  assert.equal(await main.getByLabel('工作区类型').count(), 0)
  await workspace.click()
  assert.equal(await minutes.count(), 0)
  await task.click()
  assert.equal(await count.inputValue(), '2')
  assert.equal(await minutes.inputValue(), '125')
  assert.equal(await task.getAttribute('aria-pressed'), 'true')
  console.log('PASS separate editable workspace and training requests')
}
