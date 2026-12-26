const assert = require('node:assert/strict');

async function concurrent(
  {
    shots,
    login,
    openPaper,
    waitChip,
    nextBasic,
    addFile,
    nextConfirm,
    settleList,
    openReview,
    newPaperToConfirm,
    newPaperToStep2,
    newTabForPaper,
    newPageForApp,
    chooseCategory,
  },
  { sctx, tpage, admpage },
) {
  // R47-02 concurrency 1: A confirms while B saves a different title.
  const a1 = await newPageForApp(sctx);
  await newPaperToConfirm(a1, '甲页确认的标题');
  assert.ok((await a1.locator('dialog').innerText()).includes('甲页确认的标题'));
  const b1 = await newTabForPaper(sctx, '甲页确认的标题');
  await b1.getByRole('button', { name: '继续编辑并提交' }).click();
  await b1.locator('dialog textarea[name=title]').fill('乙页修改未核对');
  await nextBasic(b1);
  assert.ok(
    (await a1.locator('dialog').innerText()).includes('甲页确认的标题'),
    'first tab still shows the reviewed title',
  );
  const [conflict1] = await Promise.all([
    a1.waitForResponse((r) => r.url().endsWith('/submit')),
    a1
      .locator('dialog')
      .getByRole('button', { name: /提交给|提交审核/ })
      .click(),
  ]);
  assert.equal(conflict1.status(), 409, 'stale confirmation is rejected by server');
  await a1.locator('dialog .lp-conflict').waitFor();
  assert.ok((await a1.locator('dialog .lp-conflict').innerText()).includes('重新加载页面'));
  await a1.screenshot({ path: shots + '/r47-02-conflict.png' });
  await openReview(tpage);
  const teacherBefore1 = await tpage.locator('.lp-item-title').allTextContents();
  console.log('conflict-before teacher titles', JSON.stringify(teacherBefore1));
  assert.equal(
    teacherBefore1.filter((x) => x === '乙页修改未核对').length,
    0,
    'unreviewed title must not reach teacher',
  );
  await a1.reload({ waitUntil: 'domcontentloaded' });
  await a1.getByRole('button', { name: '我的论文' }).waitFor();
  await settleList(a1);
  await openPaper(a1, '乙页修改未核对');
  await a1.getByRole('button', { name: '继续编辑并提交' }).click();
  await nextBasic(a1);
  await nextConfirm(a1);
  assert.ok(
    (await a1.locator('dialog').innerText()).includes('乙页修改未核对'),
    'reloaded wizard shows saved B title',
  );
  await a1
    .locator('dialog')
    .getByRole('button', { name: /提交给|提交审核/ })
    .click();
  await a1.locator('dialog').waitFor({ state: 'detached' });
  await waitChip(a1, '待导师审核');
  await openReview(tpage);
  const teacherAfter1 = await tpage.locator('.lp-item-title').allTextContents();
  console.log('conflict-after teacher titles', JSON.stringify(teacherAfter1));
  assert.equal(
    teacherAfter1.filter((x) => x === '乙页修改未核对').length,
    1,
    'teacher receives exactly one reviewed paper',
  );
  await a1.close();
  await b1.close();
  console.log('two-tab stale submit conflicts and reload confirmation PASS');

  // R47-02 concurrency 2: A edits an old form while B saves first.
  const a2 = await newPageForApp(sctx);
  await a2.getByRole('button', { name: '新建论文' }).click();
  await a2.locator('dialog textarea[name=title]').fill('甲编辑旧表单');
  await nextBasic(a2);
  await a2.locator('dialog .lp-dialog-close').click();
  await a2.locator('dialog').waitFor({ state: 'detached' });
  await a2.getByRole('button', { name: '继续编辑并提交' }).click();
  await a2.locator('dialog textarea[name=title]').fill('甲页旧表单标题');
  const b2 = await newTabForPaper(sctx, '甲编辑旧表单');
  await b2.getByRole('button', { name: '继续编辑并提交' }).click();
  await b2.locator('dialog textarea[name=title]').fill('乙页先保存标题');
  await nextBasic(b2);
  const [conflict2] = await Promise.all([
    a2.waitForResponse((r) => r.url().endsWith('/save')),
    a2.locator('dialog').getByRole('button', { name: '下一步，上传材料' }).click(),
  ]);
  assert.equal(conflict2.status(), 409, 'old form save is rejected');
  assert.equal(
    await a2.locator('dialog textarea[name=title]').inputValue(),
    '甲页旧表单标题',
    'unsaved old input preserved',
  );
  await a2.locator('dialog .lp-conflict').waitFor();
  await b2.reload({ waitUntil: 'domcontentloaded' });
  await b2.getByRole('button', { name: '我的论文' }).waitFor();
  await settleList(b2);
  await openPaper(b2, '乙页先保存标题');
  assert.equal(
    await b2.locator('.lp-detail h2').innerText(),
    '乙页先保存标题',
    'newer B title was not overwritten by old A form',
  );
  await a2.close();
  await b2.close();
  console.log('stale edit cannot overwrite newer save PASS');

  // R47-02 saveWizardMeta uses the revision visible in step 2, never a fresh fetch.
  const a6 = await newPageForApp(sctx);
  await newPaperToStep2(a6, '材料保存核对标题');
  const b6 = await newTabForPaper(sctx, '材料保存核对标题');
  await b6.getByRole('button', { name: '继续编辑并提交' }).click();
  await b6.locator('dialog textarea[name=title]').fill('乙页材料保存标题');
  await nextBasic(b6);
  const [conflict6] = await Promise.all([
    a6.waitForResponse((r) => r.url().endsWith('/save')),
    a6.locator('dialog').getByRole('button', { name: '下一步，核对材料' }).click(),
  ]);
  assert.equal(conflict6.status(), 409, 'step-2 material save uses the visible revision');
  await a6.locator('dialog .lp-conflict').waitFor();
  await b6.reload({ waitUntil: 'domcontentloaded' });
  await b6.getByRole('button', { name: '我的论文' }).waitFor();
  await settleList(b6);
  await openPaper(b6, '乙页材料保存标题');
  assert.equal(
    await b6.locator('.lp-detail h2').innerText(),
    '乙页材料保存标题',
    'step-2 save did not overwrite the newer title',
  );
  await a6.close();
  await b6.close();
  console.log('step-2 save stale revision guard PASS');

  // R47-02 concurrency 3: B appends an attachment after A's confirmation.
  const a3 = await newPageForApp(sctx);
  await newPaperToConfirm(a3, '附件核对标题');
  const b3 = await newTabForPaper(sctx, '附件核对标题');
  await b3.getByRole('button', { name: '继续编辑并提交' }).click();
  await nextBasic(b3);
  await chooseCategory(b3, '01-论文材料');
  await addFile(b3, '新增附件.txt', 'extra-attachment');
  const [conflict3] = await Promise.all([
    a3.waitForResponse((r) => r.url().endsWith('/submit')),
    a3
      .locator('dialog')
      .getByRole('button', { name: /提交给|提交审核/ })
      .click(),
  ]);
  assert.equal(conflict3.status(), 409, 'new attachment invalidates stale confirmation');
  await a3.locator('dialog .lp-conflict').waitFor();
  await openReview(tpage);
  assert.equal(
    await tpage.getByText('附件核对标题', { exact: true }).count(),
    0,
    'attachment-conflicted paper not submitted',
  );
  await a3.close();
  await b3.close();
  console.log('attachment change requires re-confirmation PASS');

  // R47-02 concurrency 4: admin reassigns advisor after A's confirmation.
  const a4 = await newPageForApp(sctx);
  await newPaperToConfirm(a4, '改派核对标题');
  await admpage.reload({ waitUntil: 'domcontentloaded' });
  await admpage.getByRole('button', { name: '档案库' }).waitFor();
  await settleList(admpage);
  await openPaper(admpage, '改派核对标题');
  await admpage.getByRole('button', { name: '改派导师' }).click();
  await admpage.locator('dialog select[name=advisorUid]').selectOption({ index: 0 });
  await admpage.locator('dialog textarea[name=reason]').fill('并发改派核对');
  await admpage.locator('dialog').getByRole('button', { name: '确认改派' }).click();
  await admpage.locator('dialog').waitFor({ state: 'detached' });
  const [conflict4] = await Promise.all([
    a4.waitForResponse((r) => r.url().endsWith('/submit')),
    a4
      .locator('dialog')
      .getByRole('button', { name: /提交给|提交审核/ })
      .click(),
  ]);
  assert.equal(conflict4.status(), 409, 'advisor reassignment invalidates stale confirmation');
  await a4.locator('dialog .lp-conflict').waitFor();
  await openReview(tpage);
  assert.equal(
    await tpage.getByText('改派核对标题', { exact: true }).count(),
    0,
    'reassigned paper not submitted with old confirmation',
  );
  await a4.close();
  console.log('advisor change requires re-confirmation PASS');

  // R47-02 busy step switch guard.
  const a5 = await newPageForApp(sctx);
  await newPaperToStep2(a5, '忙碌切换标题');
  const saveGate = Promise.withResolvers();
  await a5.route('**/papers/*/save', async (route) => {
    await saveGate.promise;
    await route.continue();
  });
  await a5.locator('dialog').getByRole('button', { name: '下一步，核对材料' }).click();
  assert.equal(
    await a5.locator('dialog').getByRole('button', { name: '上一步' }).isDisabled(),
    true,
    'step switch blocked while save is busy',
  );
  assert.equal(
    await a5.locator('dialog .lp-dialog-close').isDisabled(),
    true,
    'close blocked while save is busy',
  );
  saveGate.resolve();
  await a5.locator('dialog .lp-dialog-head h2').filter({ hasText: '确认送审' }).waitFor();
  await a5.locator('dialog .lp-dialog-close').click();
  await a5.locator('dialog').waitFor({ state: 'detached' });
  await a5.close();
  console.log('busy step switch guard PASS');

  // R47-02 isolated zero-advisor and same-name cases. Fixture users are created only in this throwaway instance.
  const same = await login('w4same', false, 'light');
  const samePage = same.page;
  await samePage.getByRole('button', { name: '新建论文' }).click();
  await samePage.locator('dialog .lp-advisor-block').waitFor();
  assert.ok(
    (await samePage.locator('dialog').innerText()).includes('导师姓名相同'),
    'same-name advisors are not presented as blind choices',
  );
  assert.ok(
    (await samePage.locator('dialog').innerText()).includes('管理员'),
    'same-name guidance points to administrator',
  );
  assert.equal(
    await samePage.locator('dialog select[name=advisorUid]').count(),
    0,
    'ambiguous same-name select is not offered',
  );
  assert.ok(
    !/w4teacher|advisor/.test(await samePage.locator('dialog').innerText()),
    'raw UIDs are not exposed in ambiguous choices',
  );
  await samePage.screenshot({ path: shots + '/r47-02-same-name.png' });
  await samePage.locator('dialog .lp-dialog-close').click();
  await samePage.locator('dialog').waitFor({ state: 'detached' });
  await same.ctx.close();
  const zero = await login('w4zero', false, 'light');
  const zeroPage = zero.page;
  await zeroPage.getByRole('button', { name: '新建论文' }).click();
  await zeroPage.locator('dialog .lp-banner-warn').waitFor();
  assert.ok(
    (await zeroPage.locator('dialog .lp-banner-warn').innerText()).includes('尚未绑定导师'),
    'zero-advisor warning is explicit',
  );
  assert.equal(
    await zeroPage.locator('dialog select[name=advisorUid]').count(),
    0,
    'no fake advisor is invented',
  );
  await zeroPage.screenshot({ path: shots + '/r47-02-zero-advisor.png' });
  await zeroPage.locator('dialog .lp-dialog-close').click();
  await zeroPage.locator('dialog').waitFor({ state: 'detached' });
  await zero.ctx.close();
  console.log('zero-advisor and same-name isolated cases PASS');
}
module.exports = { concurrent };
