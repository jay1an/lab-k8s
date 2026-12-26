const assert = require('node:assert/strict');

async function drafts(
  {
    shots,
    openPaper,
    nextBasic,
    fillReasons,
    nextConfirm,
    settleList,
    newTabForPaper,
    newPageForApp,
    setTheme,
  },
  { sctx },
) {
  // R48 save draft: save state, retry, no duplicate, partial drafts, recovery, save-and-exit, stale page.
  const dpage = await newPageForApp(sctx);
  await setTheme(dpage, 'light');
  const createGate = Promise.withResolvers();
  let createAttempts = 0;
  await dpage.route('**/papers', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    createAttempts += 1;
    if (createAttempts === 1) {
      await route.abort('failed');
      return;
    }
    await createGate.promise;
    await route.continue();
  });
  await dpage.getByRole('button', { name: '新建论文' }).click();
  let dstatus = dpage.locator('dialog .lp-save-status');
  await dstatus.waitFor();
  assert.equal(await dstatus.getAttribute('data-state'), 'unsaved', 'new draft starts unsaved');
  await dpage.locator('dialog textarea[name=title]').fill('保存草稿 QA');
  assert.equal(await dstatus.getAttribute('data-state'), 'unsaved');
  await dpage.locator('dialog').getByRole('button', { name: '保存草稿' }).click();
  await dpage.locator('dialog .lp-save-status[data-state=failed]').waitFor();
  assert.ok((await dpage.locator('dialog').innerText()).includes('保存失败'), 'save failure is visible');
  assert.equal(
    await dpage.locator('dialog textarea[name=title]').inputValue(),
    '保存草稿 QA',
    'failed save keeps input',
  );
  await dpage.screenshot({ path: shots + '/r48-save-failed.png' });
  const createResponse = dpage.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/papers'),
  );
  await dpage.locator('dialog').getByRole('button', { name: '保存草稿' }).click();
  await dpage.locator('dialog .lp-save-status[data-state=saving]').waitFor();
  await dpage.screenshot({ path: shots + '/r48-save-saving.png' });
  createGate.resolve();
  assert.equal((await createResponse).status(), 201);
  await dpage.locator('dialog .lp-save-status[data-state=saved]').waitFor();
  const repeatSave = dpage.waitForResponse((r) => r.url().endsWith('/save'));
  await dpage.locator('dialog').getByRole('button', { name: '保存草稿' }).click();
  assert.equal((await repeatSave).status(), 200);
  await dpage.locator('dialog .lp-save-status[data-state=saved]').waitFor();
  await nextBasic(dpage);
  const partialSave = dpage.waitForResponse((r) => r.url().endsWith('/save'));
  await dpage.locator('dialog').getByRole('button', { name: '保存草稿' }).click();
  assert.equal((await partialSave).status(), 200);
  await dpage.locator('dialog .lp-save-status[data-state=saved]').waitFor();
  const uploadGate = Promise.withResolvers();
  await dpage.route('**/files/chunk*', async (route) => {
    await uploadGate.promise;
    await route.continue();
  });
  const [saveChooser] = await Promise.all([
    dpage.waitForEvent('filechooser'),
    dpage.locator('dialog').getByRole('button', { name: '选择文件', exact: true }).click(),
  ]);
  await saveChooser.setFiles({
    name: 'draft-file.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('draft-file'),
  });
  await dpage.locator('dialog .lp-save-status').filter({ hasText: '附件上传中' }).waitFor();
  assert.ok((await dpage.locator('dialog .lp-save-status').innerText()).includes('未全部保存'));
  await dpage.screenshot({ path: shots + '/r48-save-uploading.png' });
  uploadGate.resolve();
  await dpage.locator('dialog .lp-files li', { hasText: 'draft-file.txt' }).waitFor();
  await dpage.waitForFunction(() => {
    const s = document.querySelector('.lp-save-status');
    return (
      s &&
      s.getAttribute('data-state') === 'saved' &&
      !s.textContent.includes('附件上传中') &&
      !s.textContent.includes('未全部保存')
    );
  });
  await fillReasons(dpage, '理论研究无数据', '仅理论证明');
  await dpage.locator('dialog .lp-save-status[data-state=unsaved]').waitFor();
  const attachmentSave = dpage.waitForResponse((r) => r.url().endsWith('/save'));
  await dpage.locator('dialog').getByRole('button', { name: '保存草稿' }).click();
  assert.equal((await attachmentSave).status(), 200);
  await dpage.locator('dialog .lp-save-status[data-state=saved]').waitFor();
  await dpage.locator('dialog .lp-dialog-close').click();
  await dpage.locator('dialog').waitFor({ state: 'detached' });
  await dpage.reload({ waitUntil: 'domcontentloaded' });
  await dpage.getByRole('button', { name: '我的论文' }).waitFor();
  await settleList(dpage);
  await dpage.locator('.lp-item-title').filter({ hasText: '保存草稿 QA' }).first().waitFor();
  const draftTitles = await dpage.locator('.lp-item-title').allTextContents();
  assert.equal(
    draftTitles.filter((t) => t === '保存草稿 QA').length,
    1,
    'repeated saves do not duplicate the draft: ' + JSON.stringify(draftTitles),
  );
  await openPaper(dpage, '保存草稿 QA');
  await dpage.getByRole('button', { name: '继续编辑并提交' }).click();
  assert.equal(await dpage.locator('dialog textarea[name=title]').inputValue(), '保存草稿 QA');
  await nextBasic(dpage);
  await dpage.locator('dialog .lp-files li', { hasText: 'draft-file.txt' }).waitFor();
  assert.equal(await dpage.locator('#lp-missing-data').inputValue(), '理论研究无数据');
  assert.equal(await dpage.locator('#lp-missing-code').inputValue(), '仅理论证明');
  await nextConfirm(dpage);
  const exitSave = dpage.waitForResponse((r) => r.url().endsWith('/save'));
  await dpage.locator('dialog').getByRole('button', { name: '保存并退出' }).click();
  assert.equal((await exitSave).status(), 200);
  await dpage.locator('dialog').waitFor({ state: 'detached' });
  assert.equal(await dpage.locator('.lp-detail h2').innerText(), '保存草稿 QA');
  // stale save form
  await dpage.getByRole('button', { name: '继续编辑并提交' }).click();
  await dpage.locator('dialog textarea[name=title]').fill('保存草稿旧表单');
  const dother = await newTabForPaper(sctx, '保存草稿 QA');
  await dother.getByRole('button', { name: '继续编辑并提交' }).click();
  await dother.locator('dialog textarea[name=title]').fill('保存草稿新标题');
  const otherSave = dother.waitForResponse((r) => r.url().endsWith('/save'));
  await dother.locator('dialog').getByRole('button', { name: '保存草稿' }).click();
  assert.equal((await otherSave).status(), 200);
  const [saveConflict] = await Promise.all([
    dpage.waitForResponse((r) => r.url().endsWith('/save')),
    dpage.locator('dialog').getByRole('button', { name: '保存草稿' }).click(),
  ]);
  assert.equal(saveConflict.status(), 409, 'stale save draft is rejected');
  await dpage.locator('dialog .lp-conflict').waitFor();
  assert.equal(await dpage.locator('dialog textarea[name=title]').inputValue(), '保存草稿旧表单');
  await dother.reload({ waitUntil: 'domcontentloaded' });
  await dother.getByRole('button', { name: '我的论文' }).waitFor();
  await settleList(dother);
  await openPaper(dother, '保存草稿新标题');
  assert.equal(
    await dother.locator('.lp-detail h2').innerText(),
    '保存草稿新标题',
    'old save cannot overwrite newer title',
  );
  await dpage.close();
  await dother.close();
  console.log('save draft states, retry, recovery and stale page PASS');
}
module.exports = { drafts };
