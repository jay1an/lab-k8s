// Drive the real Nextcloud app on loopback. Drop the reply *after* the server
// commits a chunk, then open the draft in an independent browser context.
const assert = require('node:assert/strict')
const {createHash} = require('node:crypto')

async function choose(page, scope, name, file) {
  const wait = page.waitForEvent('filechooser')
  await scope.getByRole('button', {name, exact:true}).click()
  await (await wait).setFiles(file)
}

async function edit(page, title) {
  await page.locator('.lp-item').filter({hasText:title}).click()
  await page.getByRole('button', {name:'继续编辑并提交'}).click()
  const dialog = page.locator('dialog[open]')
  await dialog.getByRole('button', {name:'下一步，上传材料'}).click()
  await dialog.getByRole('heading', {name:'上传论文材料'}).waitFor()
  return dialog
}

async function verifyResume(browser, first, title) {
  const origin = new URL(first.url()).origin
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const bytes = Buffer.alloc(1024 * 1024 + 9, 77)
  const file = {name:'原始观测数据.csv', mimeType:'text/csv', buffer:bytes}
  // Both tabs initially read the same revision. A newer save in the first
  // editor must invalidate the stale one without submitting its changes.
  const peer = await first.context().newPage()
  peer.setDefaultTimeout(14000)
  await peer.goto(first.url(), {waitUntil:'domcontentloaded'})
  await peer.locator('.lp-item').filter({hasText:title}).click()
  await peer.getByRole('button', {name:'继续编辑并提交'}).click()
  const stale = peer.locator('dialog[open]')
  await stale.locator('textarea[name=title]').fill('旧标签页修改的标题')
  const dialog = await edit(first, title)
  const save = peer.waitForResponse(response=>response.url().endsWith('/save'))
  await stale.getByRole('button', {name:'保存草稿'}).click()
  assert.equal((await save).status(),409)
  await stale.locator('.lp-conflict').waitFor()
  assert.equal(await stale.locator('textarea[name=title]').inputValue(),'旧标签页修改的标题')
  await peer.close()
  console.log('PASS two tabs, stale draft save rejected, original edit retained')
  const received = Promise.withResolvers()
  const interrupt = Promise.withResolvers()
  let savedOffset = null
  await first.route('**/files/chunk?*', async route => {
    const response = await route.fetch()
    savedOffset = (await response.json()).data.offset
    await response.dispose()
    received.resolve()
    await interrupt.promise
    await route.abort('failed')
  }, {times:1})
  await choose(first, dialog, '选择文件', file)
  await dialog.locator('.lp-reasons summary').click()
  const reason = dialog.locator('#lp-missing-data')
  try {
    await Promise.race([received.promise,first.waitForTimeout(10000)])
    assert.equal(savedOffset,1024*1024)
    await reason.fill('训练数据暂缺')
    await reason.evaluate(field => field.setSelectionRange(2,4))
  } finally {
    interrupt.resolve()
  }
  await dialog.locator('.lp-uploads li').filter({hasText:'上传失败'}).waitFor()
  assert.deepEqual(await reason.evaluate(field => [
    document.activeElement === field, field.value, field.selectionStart, field.selectionEnd,
  ]),[true,'训练数据暂缺',2,4])
  assert.equal(savedOffset, 1024 * 1024)
  const url = first.url()
  const cookies = await first.context().cookies()
  await first.close()

  const blank = await browser.newContext({serviceWorkers:'block'})
  try {
    await blank.route('**/*', route => new URL(route.request().url()).origin === origin
      ? route.continue() : route.abort())
    await blank.addCookies(cookies)
    const page = await blank.newPage()
    page.setDefaultTimeout(14000)
    const offsets = []
    page.on('request', request => {
      const url = new URL(request.url())
      if (url.pathname.endsWith('/files/chunk')) offsets.push(Number(url.searchParams.get('offset')))
    })
    await page.goto(url, {waitUntil:'domcontentloaded'})
    const editDialog = await edit(page, title)
    const row = editDialog.locator('.lp-uploads li').filter({hasText:file.name})
    await row.filter({hasText:'待恢复'}).waitFor()
    await editDialog.getByRole('button', {name:'下一步，核对材料'}).click()
    await editDialog.locator('.lp-banner-error').waitFor()

    await choose(page, row, '重新选择文件', {...file,buffer:Buffer.alloc(bytes.length, 48)})
    await row.filter({hasText:'内容与上次选择的文件不同'}).waitFor()
    assert.deepEqual(offsets, [])
    const finished = page.waitForResponse(response => response.url().endsWith('/files/complete'))
    await choose(page, row, '重新选择文件', file)
    const entry = (await (await finished).json()).data
    assert.equal(entry.sha256, createHash('sha256').update(bytes).digest('hex'))
    assert.deepEqual(offsets,[savedOffset])
    await editDialog.locator('.lp-files li').filter({hasText:file.name}).last().waitFor()
    await row.waitFor({state:'detached'})
    console.log('PASS lost chunk response, independent device, wrong content rejected, final 9 bytes resumed')
  } finally {
    await blank.close()
  }
}

module.exports = {verifyResume}
