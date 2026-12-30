const assert = require('node:assert/strict');
const fs = require('node:fs');

const filename = '论文 #1.PDF';

async function samplePdf(page) {
  const printer = await page.context().newPage();
  try {
    await printer.setContent('<p>Page one</p><p style="break-before:page">Page two</p>');
    return await printer.pdf({ format: 'A4' });
  } finally {
    await printer.close();
  }
}

async function verifyPreview(page, bytes, { scope, escape = false, screenshot }) {
  const row = page.locator(scope + ' .lp-file-row').filter({ hasText: filename }).first();
  const events = [];
  const download = () => events.push('download');
  const popup = () => events.push('popup');
  page.on('download', download);
  page.on('popup', popup);
  try {
    await row.getByRole('button', { name: '预览' }).click();
    const dialog = page.getByRole('dialog', { name: '预览 ' + filename });
    const reader = dialog.frameLocator('iframe');
    await reader.locator('.page[data-page-number="1"] canvas').first().waitFor();
    const number = reader.locator('#pageNumber');
    await number.fill('2');
    await number.press('Enter');
    await reader.locator('.page[data-page-number="2"] canvas').first().waitFor();
    await reader.getByText('Page two', { exact: true }).first().waitFor();
    assert.equal(await number.inputValue(), '2');
    if (screenshot) await page.screenshot({ path: screenshot });
    const link = dialog.getByRole('link', { name: '下载' });
    assert.equal(await link.getAttribute('href'), await row.getByRole('link', { name: '下载' }).getAttribute('href'));
    assert.deepEqual(events, [], 'preview must stay on the paper page without a download');
    if (!escape) {
      const [original] = await Promise.all([page.waitForEvent('download'), link.click()]);
      assert.equal(original.suggestedFilename(), filename);
      assert.deepEqual(fs.readFileSync(await original.path()), bytes);
      assert.deepEqual(events.splice(0), ['download']);
    }
    if (escape) await page.keyboard.press('Escape');
    else await dialog.getByRole('button', { name: '关闭预览' }).click();
    await dialog.waitFor({ state: 'detached' });
    assert.deepEqual(events, [], 'preview must stay on the paper page without a download');
    await row.waitFor();
    const [file] = await Promise.all([
      page.waitForEvent('download'),
      row.getByRole('link', { name: '下载' }).click(),
    ]);
    assert.equal(file.suggestedFilename(), filename);
    assert.deepEqual(fs.readFileSync(await file.path()), bytes);
    assert.deepEqual(events, ['download']);
  } finally {
    page.off('download', download);
    page.off('popup', popup);
  }
}

module.exports = { filename, samplePdf, verifyPreview };
