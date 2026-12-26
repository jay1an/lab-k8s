// Use the actual browser directory picker. No API call writes the paper for us.
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const path = require('node:path')
const os = require('node:os')
const { verifyImport } = require('./paper-import.cjs')

async function attachCode(page, dialog) {
  const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'paper-fixture-'))
  try {
    const source = path.join(tmp, '训练')
    await fs.mkdir(path.join(source, 'src'), {recursive:true})
    await fs.writeFile(path.join(source, 'src', 'train.py'), 'print(42)')
    await dialog.getByRole('button', { name: /^实验代码/ }).click()
    const chooser = page.waitForEvent('filechooser')
    await dialog.getByRole('button', {name:'选择文件夹', exact:true}).click()
    await (await chooser).setFiles(source)
    await dialog.locator('.lp-file-name[title="04-实验代码/训练/src/train.py"]').waitFor()
  } finally {
    await fs.rm(tmp, {recursive:true, force:true})
  }
}

async function verifyMaterials(page, fixture, dialog, width, screenshot) {
  const raw = width === 390
  const category = raw ? '02-原始数据' : '06-实验结果'
  await dialog.getByRole('button', {name:raw ? /^原始数据/ : /^补充材料/}).click()
  if (!raw) await dialog.getByLabel('补充材料类别').selectOption(category)
  await verifyImport(page, fixture, dialog, width, screenshot)
  await dialog.locator('.lp-file-name[title^="' + category + '/"]').filter({hasText:'观测值'}).waitFor()
  const data = dialog.locator('#lp-missing-data')
  const code = dialog.locator('#lp-missing-code')
  if (raw) {
    // Filling a gap must not erase a previously typed explanation.
    assert.equal(await data.inputValue(), '理论研究，无实验数据')
    await data.fill('')
    await attachCode(page, dialog)
    await dialog.getByRole('button', {name: /^实验代码.*1 个文件/}).waitFor()
    assert.equal(await dialog.locator('.lp-reasons').count(), 0)
  } else {
    await dialog.locator('.lp-reasons summary').click()
    await dialog.getByRole('button', {name:'下一步，核对材料'}).click()
    await code.waitFor()
    assert.equal(await code.getAttribute('aria-invalid'), 'true')
    assert.ok(await code.evaluate(field => document.activeElement === field))
    await dialog.getByRole('button',{name:/^实验代码/,pressed:true}).waitFor()
    await screenshot(page,'reason',width)
    await code.fill('理论推导，\n无需代码')
    assert.equal(await code.getAttribute('aria-invalid'), null)
    assert.equal(await data.inputValue(),'理论研究，无实验数据')
  }
  await screenshot(page,'ready',width)
  console.log('PASS upload routing, preserved edits and missing-material focus', width)
}

module.exports = {verifyMaterials}
