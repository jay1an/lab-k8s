// Read-only browser check. No creation, installation or access to a workspace.
const assert = require('node:assert/strict')
const inventory = require('../../../web/lab-portal/src/lib/workspace_components.json')

module.exports = async function checkWorkspaceComponents(page, uri) {
  const rows = page.locator('.env-row')
  const dialog = page.getByRole('dialog')
  await rows.nth(inventory.length - 1).waitFor()
  await rows.first().getByRole('link', {name:/版本记录/}).waitFor()
  assert.equal(await rows.count(), inventory.length)
  const visited = new Set()
  for (const row of await rows.all()) {
    const href = await row.getByRole('link', {name:/创建工作区/}).getAttribute('href')
    const query = new URL(href, uri).searchParams
    const image = inventory.find(item => item.template_slug === query.get('template') &&
      item.template_version_id === query.get('revision') && item.environment === query.get('environment'))
    assert.ok(image && !visited.has(image), 'catalog must identify each pinned environment exactly once')
    visited.add(image)
    const summary = await row.innerText()
    assert.ok(summary.includes('Python ' + image.tools.Python))
    await row.getByRole('button', {name:/组件与版本/}).click()
    const packages = dialog.locator('.env-packages')
    assert.equal(await packages.locator('dt').count(), Object.keys(image.packages).length)
    const name = image.tools.CUDA ? 'torch' : 'pip'
    await dialog.getByRole('searchbox').fill(name.toUpperCase())
    const pair = packages.locator('div').filter({has:page.getByText(name, {exact:true})})
    assert.equal(await pair.locator('dd').innerText(), image.packages[name])
    await page.keyboard.press('Escape')
    await dialog.waitFor({state:'detached'})
  }
  await page.getByRole('button', {name:'自定义环境'}).click()
  await dialog.getByRole('textbox', {name:'额外的 Python 包'}).fill('pandas>=2, <3')
  await dialog.getByRole('link', {name:/用此基础环境/}).click()
  await page.getByRole('region', {name:'项目依赖'}).getByText("python -m pip install 'pandas>=2,<3'").waitFor()
  assert.ok(!page.url().includes('pandas'))
  await page.getByRole('button', {name:'移除清单'}).click()
  await page.getByRole('region', {name:'项目依赖'}).waitFor({state:'detached'})
  await page.goto(uri)
  await rows.nth(inventory.length - 1).waitFor()
  console.log('PASS official package versions, search, manual setup and removal without submitting')
}
