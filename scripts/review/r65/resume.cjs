// Inspect the CPU notebook dialog without publishing a write. During the live
// round trip the caller separately arms exactly one start for the QA workspace.
const assert = require('node:assert/strict')

async function pick(page, name) {
  const open = page.getByRole('button', {name:'用 CPU 查看', exact:true})
  await open.click()
  const dialog = page.getByRole('dialog', {name:'用 CPU 工作区查看结果'})
  await dialog.waitFor()
  if (name) {
    assert(/^r58-[a-f0-9]{10}$/.test(name))
    const select = dialog.getByLabel('CPU 工作区', {exact:true})
    if (await select.count()) {
      await select.selectOption({label:name})
      assert.equal(await select.locator('option:checked').textContent(), name)
    } else await dialog.getByText(name, {exact:true}).waitFor()
    await dialog.getByText(/1 核 · 2 GiB/).waitFor()
  }
  const start = dialog.getByRole('button', {name:name ? /^启动工作区$/ : /^(启动工作区|更新并启动)$/})
  await dialog.locator('button.btn-primary:enabled').waitFor()
  await start.waitFor()
  assert(await start.isEnabled(),'confirmation stayed disabled')
  assert(await dialog.evaluate(el=>{
    const box=el.getBoundingClientRect()
    return el.scrollWidth<=el.clientWidth+1 && box.left>=0 && box.right<=innerWidth+1 && box.bottom<=innerHeight+1
  }), 'dialog exceeds viewport')
  return start
}

async function cancel(page, path, name) {
  const launch = await pick(page,name)
  if (path) await page.screenshot({path})
  await page.keyboard.press('Escape')
  await launch.waitFor({state:'hidden'})
  console.log('PASS CPU confirmation, mobile dimensions and keyboard dismissal')
}

module.exports={pick,cancel}
