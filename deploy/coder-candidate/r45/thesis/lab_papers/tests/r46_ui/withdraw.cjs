const assert = require('node:assert/strict');

async function withdraw(
  {
    base,
    shots,
    openPaper,
    waitChip,
    nextBasic,
    nextConfirm,
    submitWizard,
    settleList,
    openReview,
    newPageForApp,
    setTheme,
  },
  { sctx, tpage, admpage, mobile },
) {
  // R48 withdraw: cancel/confirm, retain material, enter edit, re-submit.
  const wpage = await newPageForApp(sctx);
  await setTheme(wpage, 'light');
  await openPaper(wpage, 'Mobile QA 论文');
  assert.equal(
    await wpage.getByRole('button', { name: '保存草稿', exact: true }).count(),
    0,
    'review original offers no save draft',
  );
  assert.equal(
    await wpage.getByRole('button', { name: '选择文件', exact: true }).count(),
    0,
    'review original files stay read-only',
  );
  assert.equal(
    await wpage.getByRole('button', { name: '重命名', exact: true }).count(),
    0,
    'review original files cannot be renamed',
  );
  // The advisor has the old version open before the student withdraws it.
  await openReview(tpage);
  await openPaper(tpage, 'Mobile QA 论文');
  await tpage.getByRole('button', { name: '确认通过', exact: true }).click();
  const staleDecision = tpage.getByRole('dialog', { name: '通过审核并归档？' });
  await staleDecision.waitFor();
  let withdrawPosts = 0;
  wpage.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/withdraw')) withdrawPosts += 1;
  });
  const withdrawButton = wpage.getByRole('button', { name: '撤回并编辑' });
  await withdrawButton.waitFor();
  await withdrawButton.click();
  await wpage.locator('dialog').waitFor();
  const withdrawCopy = await wpage.locator('dialog').innerText();
  assert.ok(withdrawCopy.includes('移出导师待审核'), 'withdraw copy explains leaving review');
  assert.match(withdrawCopy, /版本.*附件.*保留/, 'withdraw copy explains retained paper/files');
  assert.ok(withdrawCopy.includes('重新送审'), 'withdraw copy explains re-submit');
  await wpage.screenshot({ path: shots + '/r48-withdraw.png' });
  await wpage.locator('dialog').getByRole('button', { name: '暂不撤回' }).click();
  await wpage.locator('dialog').waitFor({ state: 'detached' });
  assert.equal(withdrawPosts, 0, 'cancel does not POST withdraw');
  await wpage.locator('.lp-chip-state').filter({ hasText: '待导师审核' }).waitFor();
  await withdrawButton.click();
  const [withdrawResponse] = await Promise.all([
    wpage.waitForResponse((r) => r.url().endsWith('/withdraw')),
    wpage.locator('dialog').getByRole('button', { name: '确认撤回并编辑' }).click(),
  ]);
  assert.equal(withdrawResponse.status(), 200);
  const [denied] = await Promise.all([
    tpage.waitForResponse((response) => response.url().endsWith('/approve')),
    staleDecision.getByRole('button', { name: '通过并归档' }).click(),
  ]);
  assert.equal(denied.status(), 409, 'advisor cannot approve a withdrawn revision');
  await tpage.locator('.lp-banner-error').filter({ hasText: '核对' }).waitFor();
  assert.equal(await tpage.locator('.lp-detail').count(), 0, 'stale review and actions disappeared');
  await wpage.locator('dialog .lp-dialog-head h2').filter({ hasText: '编辑论文' }).waitFor();
  assert.equal(await wpage.locator('dialog textarea[name=title]').inputValue(), 'Mobile QA 论文');
  assert.ok(
    (await wpage.locator('dialog').innerText()).includes('版本 1'),
    'withdraw keeps the same paper version',
  );
  await openReview(tpage);
  assert.equal(
    await tpage.getByText('Mobile QA 论文', { exact: true }).count(),
    0,
    'withdrawn paper leaves review list',
  );
  await wpage.locator('dialog textarea[name=title]').fill('Mobile QA 撤回后再送');
  await nextBasic(wpage);
  await wpage.locator('dialog .lp-files li', { hasText: 'mobile.txt' }).waitFor();
  await nextConfirm(wpage);
  await submitWizard(wpage);
  await waitChip(wpage, '待导师审核');
  assert.ok(
    (await wpage.locator('.lp-history').innerText()).includes('撤回'),
    'withdraw history is retained after re-submit',
  );
  await openReview(tpage);
  assert.equal(
    await tpage.getByText('Mobile QA 撤回后再送', { exact: true }).count(),
    1,
    'withdrawn paper is re-submitted once',
  );
  if (await setTheme(wpage, 'dark')) {
    await wpage.getByRole('button', { name: '撤回并编辑' }).click();
    await wpage.screenshot({ path: shots + '/r48-withdraw-dark.png' });
    await wpage.locator('dialog').getByRole('button', { name: '暂不撤回' }).click();
    await setTheme(wpage, 'light');
  }
  const mobileWithdraw = await mobile.ctx.newPage();
  mobileWithdraw.setDefaultTimeout(15000);
  await mobileWithdraw.goto(base + '/index.php/apps/lab_papers/', {
    waitUntil: 'domcontentloaded',
    timeout: 30000,
  });
  await mobileWithdraw.getByRole('button', { name: '我的论文' }).waitFor();
  await settleList(mobileWithdraw);
  await setTheme(mobileWithdraw, 'light');
  await openPaper(mobileWithdraw, 'Mobile QA 撤回后再送');
  await mobileWithdraw.getByRole('button', { name: '撤回并编辑' }).click();
  await mobileWithdraw.screenshot({ path: shots + '/r48-withdraw-mobile.png' });
  await mobileWithdraw.locator('dialog').getByRole('button', { name: '暂不撤回' }).click();
  if (await setTheme(mobileWithdraw, 'dark')) {
    await mobileWithdraw.getByRole('button', { name: '撤回并编辑' }).click();
    await mobileWithdraw.screenshot({ path: shots + '/r48-withdraw-mobile-dark.png' });
    await mobileWithdraw.locator('dialog').getByRole('button', { name: '暂不撤回' }).click();
  }
  await mobileWithdraw.close();
  await wpage.close();
  console.log('withdraw cancel/confirm/retain/edit/re-submit PASS');

  // R48 withdraw 409 on a stale old page after admin reassignment.
  const stalePage = await newPageForApp(sctx);
  await openPaper(stalePage, 'Queue QA 论文');
  await stalePage.getByRole('button', { name: '撤回并编辑' }).waitFor();
  await admpage.reload({ waitUntil: 'domcontentloaded' });
  await admpage.getByRole('button', { name: '档案库' }).waitFor();
  await settleList(admpage);
  await openPaper(admpage, 'Queue QA 论文');
  await admpage.getByRole('button', { name: '改派导师' }).click();
  await admpage.locator('dialog select[name=advisorUid]').selectOption({ index: 0 });
  await admpage.locator('dialog textarea[name=reason]').fill('R48 撤回并发核对');
  await admpage.locator('dialog').getByRole('button', { name: '确认改派' }).click();
  await admpage.locator('dialog').waitFor({ state: 'detached' });
  await stalePage.getByRole('button', { name: '撤回并编辑' }).click();
  const [staleWithdraw] = await Promise.all([
    stalePage.waitForResponse((r) => r.url().endsWith('/withdraw')),
    stalePage.locator('dialog').getByRole('button', { name: '确认撤回并编辑' }).click(),
  ]);
  assert.equal(staleWithdraw.status(), 409, 'stale withdraw is rejected');
  await stalePage.locator('.lp-banner-error').filter({ hasText: '撤回未完成' }).waitFor();
  assert.ok(
    (await stalePage.locator('.lp-banner-error').innerText()).includes('核对'),
    'withdraw 409 asks for re-check',
  );
  assert.equal(await stalePage.locator('dialog').count(), 0, 'stale withdraw does not enter edit');
  await stalePage.locator('.lp-chip-state').filter({ hasText: '待导师审核' }).waitFor();
  await openReview(tpage);
  assert.equal(
    await tpage.getByText('Queue QA 论文', { exact: true }).count(),
    1,
    'stale withdraw does not auto-submit or remove',
  );
  await stalePage.close();
  console.log('withdraw 409 stale page PASS');

  // R48 locked originals expose no save/withdraw/edit controls.
  const locked = await newPageForApp(sctx);
  await openPaper(locked, 'Desktop QA 论文');
  assert.equal(
    await locked.getByRole('button', { name: '撤回并编辑', exact: true }).count(),
    0,
    'approved original offers no withdraw',
  );
  assert.equal(
    await locked.getByRole('button', { name: '保存草稿', exact: true }).count(),
    0,
    'locked original offers no save draft',
  );
  assert.equal(
    await locked.getByRole('button', { name: '保存并退出', exact: true }).count(),
    0,
    'locked original offers no save and exit',
  );
  assert.equal(
    await locked.getByRole('button', { name: '继续编辑并提交', exact: true }).count(),
    0,
    'locked original cannot enter edit',
  );
  assert.equal(
    await locked.getByRole('button', { name: '编辑基本信息', exact: true }).count(),
    0,
    'locked original cannot edit basics',
  );
  await locked.close();
  console.log('locked original controls PASS');
}
module.exports = { withdraw };
