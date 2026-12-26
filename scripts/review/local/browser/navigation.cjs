// The overview must not be the only way back to Coder or to saved results.
// Exercise the same keyboard path on a compact portrait and a short landscape screen.
const assert = require('node:assert/strict')

async function navigation(page, { capture, projects }) {
  const viewport = page.viewportSize()
  const compact = viewport.width <= 900
  const trigger = page.getByRole('button', { name: '打开导航' })
  const dialog = page.getByRole('dialog', { name: '导航' })
  if (compact) await trigger.click()
  const root = page.locator('.sidebar:visible')
  const service = root.getByRole('navigation', { name: '服务入口' })
  const drive = service.getByRole('link', { name: /打开 Nextcloud 网盘/ })
  const coder = service.getByRole('link', { name: 'Coder 工作区' })
  assert.equal(await drive.getAttribute('href'), 'https://cloud.lab.apple1ab.site/')
  assert.equal(await coder.getAttribute('href'), '/workspaces')
  for (const link of [drive, coder]) {
    const rect = await link.boundingBox()
    assert.ok(rect.y >= 0 && rect.y + rect.height <= viewport.height)
  }
  const folders = root.getByRole('navigation', { name: 'Nextcloud 网盘' })
  await folders.getByRole('link', { name: /我的实验文件/ }).waitFor()
  for (const name of ['我的项目', '训练结果']) {
    const link = folders.getByRole('link', { name: new RegExp(name) })
    assert.equal(await link.count(), projects ? 1 : 0)
    if (!projects) continue
    const url = new URL(await link.getAttribute('href'))
    assert.equal(url.origin, 'https://cloud.lab.apple1ab.site')
    assert.equal(url.searchParams.get('redirectUrl'), '/apps/files/files?dir=' + encodeURIComponent('/' + name))
  }
  await page.evaluate(() => document.fonts.ready)
  assert.deepEqual(await folders.locator('a').evaluateAll(links => links.filter(link => {
    const range = document.createRange()
    range.selectNodeContents(link.querySelector('.nav-label'))
    return range.getClientRects().length !== 1 || link.scrollWidth > link.clientWidth
  }).map(link => link.innerText)), [])
  if (capture) {
    await capture('navigation')
    const models = await folders.getByRole('link', { name: '公共模型' }).boundingBox()
    const footer = await root.locator('.sidebar-footer').boundingBox()
    assert.ok(models.y + models.height <= footer.y, 'shortcuts clipped above the footer')
  }
  if (compact) {
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    assert.ok(await trigger.evaluate(button => button === document.activeElement))
    if (capture) {
      await page.setViewportSize({ width: 740, height: 320 })
      await trigger.click()
      const guide = dialog.getByRole('link', { name: '使用指南' })
      await guide.focus()
      const box = await guide.boundingBox()
      assert.ok(box.y >= 0 && box.y + box.height <= 320)
      await page.keyboard.press('Escape')
      await dialog.waitFor({ state: 'hidden' })
      await page.setViewportSize(viewport)
    }
  }
}

module.exports = { navigation }
