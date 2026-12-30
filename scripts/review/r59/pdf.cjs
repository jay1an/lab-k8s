// Exercise the installed viewer, including its real CSP, worker and fonts.
// The only document bytes come from a browser route. Do not open any record.
const assert = require('node:assert/strict')
const { samplePdf } = require('../../../deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_ui/preview.cjs')

async function checkReader(page) {
  const bytes = await samplePdf(page)
  const url = new URL('/apps/lab_papers/qa-reader-fixture?fileId=sample', page.url()).href
  const downloads = []
  const record = file => downloads.push(file)
  const serve = route => route.fulfill({
    status: 200,
    contentType: 'application/octet-stream',
    headers: { 'Content-Disposition': 'attachment; filename="sample.pdf"', 'Cache-Control': 'no-store' },
    body: bytes,
  })
  await page.route(url, serve)
  page.on('download', record)
  try {
    await page.evaluate(async file => {
      const entry = document.querySelector('script[src*="/lab_papers/js/r46/workspace.js"]')
      function load(name) {
        const src = new URL(name + '.js', entry.src)
        src.search = new URL(entry.src).search
        return import(src.href)
      }
      const [{ h }, { previewPdf }, { configureReader }] =
        await Promise.all(['paper', 'preview', 'pdfreader'].map(load))
      previewPdf(h, configureReader, file, 'sample.pdf')
    }, url)
    const dialog = page.locator('dialog.lp-preview')
    const reader = dialog.frameLocator('iframe')
    await reader.locator('.page[data-page-number="1"] canvas').first().waitFor()
    const number = reader.locator('#pageNumber')
    await number.fill('2')
    await number.press('Enter')
    await reader.getByText('Page two', {exact: true}).first().waitFor()
    assert.equal(await number.inputValue(), '2')
    assert.equal(downloads.length, 0)
    // Chromium sends native downloads outside Playwright's intercepted fetch.
    // Exercise those against a real attachment in the disposable role test only.
    const link = dialog.getByRole('link', { name: '下载' })
    assert.equal(await link.getAttribute('href'), url)
    assert.equal(await link.getAttribute('download'), 'sample.pdf')
    await dialog.getByRole('button', {name:'关闭预览'}).click()
    await dialog.waitFor({state:'detached'})
    await page.locator('dialog textarea[name=title]').waitFor()
    console.log('PASS installed PDF viewer, browser-only sample, page 2 and original file link')
  } finally {
    await page.unroute(url, serve)
    page.off('download', record)
  }
}

module.exports = { checkReader }
