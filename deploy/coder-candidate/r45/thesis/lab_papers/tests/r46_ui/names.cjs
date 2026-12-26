const assert = require('node:assert/strict');

async function names({ shots, login, nextBasic, chooseCategory, addFile, fillReasons, nextConfirm }) {
  for (const [user, expected, message] of [
    ['pendingstudent', '', '补录你的姓名'],
    ['namedstudent', '林文', '导师姓名待补录'],
  ]) {
    const { page, ctx } = await login(user, true, 'light');
    const dialog = page.locator('dialog');
    const authors = dialog.locator('input[name=authors]');
    await page.getByRole('button', { name: '新建论文' }).click();
    await dialog.locator('textarea[name=title]').fill('待完善个人资料');
    assert.equal(await authors.inputValue(), expected, 'neither login nor title belongs in authors');
    await dialog.getByRole('button', { name: '保存草稿' }).click();
    await dialog.locator('.lp-save-status[data-state=saved]').waitFor();
    if (!expected) await authors.fill('沈文');
    // Hold only the background list refresh while the student begins
    // attaching a file. Finishing that read must not replace the input.
    await page.locator('.lp-refresh:enabled').waitFor();
    const gate = Promise.withResolvers();
    await page.route(
      '**/papers?**',
      async (route) => {
        await gate.promise;
        await route.continue();
      },
      { times: 1 },
    );
    await nextBasic(page);
    await page.locator('.lp-refresh:disabled').waitFor();
    const controls = await dialog.locator('.lp-upload-buttons').elementHandle();
    gate.resolve();
    await page.locator('.lp-refresh:enabled').waitFor();
    assert.equal(await controls.evaluate((row) => row.isConnected), true, 'keep file controls while loading');
    await chooseCategory(page, '01-论文材料');
    await addFile(page, '正文.txt', 'paper');
    await fillReasons(page, '理论研究无数据', '仅理论证明');
    await nextConfirm(page);
    await dialog.getByText(message, { exact: false }).first().waitFor();
    assert.equal(await dialog.getByRole('button', { name: '提交审核' }).isDisabled(), true);
    await page.screenshot({ path: shots + '/' + user + '.png' });
    await dialog.getByRole('button', { name: '保存并退出' }).click();
    await dialog.waitFor({ state: 'detached' });
    await page.reload();
    await page.locator('.lp-item-title').filter({ hasText: '待完善个人资料' }).waitFor();
    await ctx.close();
  }
  console.log('PASS drafts without a profile name and review blocked for unnamed student or advisor');
}

module.exports = { names };
