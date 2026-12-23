// Read-only QA account after its temporary GPU grant expires. The caller
// blocks writes. Leave the request without pressing the submit button.
const assert = require('node:assert/strict')

module.exports = async function setupReturn(page) {
  const url = page.url()
  const apply = page.getByRole('link', { name: '重新申请', exact: true })
  const create = page.getByRole('button', { name: '创建并启动' })
  const name = page.getByLabel('工作区名称')
  const memory = page.getByLabel('内存（GiB）')
  const model = page.getByLabel('显卡型号')
  const image = page.getByLabel('基础环境')
  await apply.waitFor()
  assert(await create.isDisabled())
  await name.fill('model-bench')
  await memory.fill('1')
  const before = [await model.inputValue(), await image.inputValue()]
  await apply.click()
  await page.getByRole('heading', { name: '申请额外 GPU' }).waitFor()
  assert.equal(await page.getByLabel('整卡数量').inputValue(), '1')
  assert(!page.url().includes('model-bench'))
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  await page.getByRole('link', { name: '返回创建工作区' }).click()
  await page.waitForURL(url)
  await apply.waitFor()
  assert.equal(await name.inputValue(), 'model-bench')
  assert.equal(await memory.inputValue(), '1')
  assert.deepEqual([await model.inputValue(), await image.inputValue()], before)
  assert(await create.isDisabled())
  assert.equal(await page.getByRole('link', { name: '在 Coder 中创建' }).count(), 0)
  console.log('PASS expired QA grant, application detour, original fields, both creation paths blocked')
}
