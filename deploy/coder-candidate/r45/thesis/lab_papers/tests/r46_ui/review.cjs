const assert = require('node:assert/strict');
const fs = require('node:fs');
const { filename, samplePdf, verifyPreview } = require('./preview.cjs');
const { checkChinese } = require('../../../../../../../scripts/review/local/browser/launch.cjs');

async function review({
  base,
  shots,
  login,
  openPaper,
  waitChip,
  portalMenu,
  nextBasic,
  addFile,
  fillReasons,
  nextConfirm,
  submitWizard,
  chooseCategory,
  setTheme,
}) {
  const student = await login('student', false, 'light');
  const sp = student.page;
  await checkChinese(sp);
  await portalMenu(sp);
  await sp.goto(base + '/index.php/apps/lab_papers/', { waitUntil: 'domcontentloaded', timeout: 30000 });
  await sp.getByRole('button', { name: '我的论文' }).waitFor();
  await setTheme(sp, 'light');
  await sp.getByRole('button', { name: '新建论文' }).click();
  await sp.locator('dialog textarea[name=title]').fill('Desktop QA 论文');
  await sp.screenshot({ path: shots + '/r47-02-basic-light.png' });
  await nextBasic(sp);
  await chooseCategory(sp, '01-论文材料');
  await addFile(sp, '论文.txt', 'paper');
  const dlRow = sp
    .locator('dialog .lp-file-group')
    .filter({ hasText: '论文材料' })
    .first()
    .locator('.lp-files li', { hasText: '论文.txt' })
    .first();
  assert.equal(await dlRow.getByText('预览', { exact: true }).count(), 0);
  const dlLink = dlRow.getByRole('link', { name: '下载' });
  assert.ok((await dlLink.getAttribute('href')).startsWith('/'));
  const [pdf] = await Promise.all([sp.waitForEvent('download'), dlLink.click()]);
  assert.equal(fs.readFileSync(await pdf.path()).toString(), 'paper');
  const bytes = await samplePdf(sp);
  await addFile(sp, filename, bytes);
  await verifyPreview(sp, bytes, { scope: 'dialog', escape: true, screenshot: shots + '/pdf-student.png' });
  await chooseCategory(sp, '08-其他材料');
  await addFile(sp, '论文.txt', 'paper-other');
  await sp.locator('dialog').getByRole('button', { name: '从网盘选取' }).click();
  await sp.locator('dialog select').first().selectOption('Documents');
  await sp
    .locator('dialog .lp-dav-list li', { hasText: 'import-personal.txt' })
    .getByRole('button', { name: '导入' })
    .click();
  await sp.locator('.lp-dav-result').filter({ hasText: '已导入 1 / 1' }).waitFor();
  await sp.locator('dialog .lp-dialog-close').click();
  await sp.locator('dialog .lp-dialog-head h2').filter({ hasText: '上传论文材料' }).waitFor();
  await sp.locator('dialog').getByRole('button', { name: '从网盘选取' }).click();
  await sp.locator('dialog select').first().selectOption('datasets');
  await sp
    .locator('dialog .lp-dav-list li', { hasText: 'existing.txt' })
    .getByRole('button', { name: '导入' })
    .click();
  await sp.locator('.lp-dav-result').filter({ hasText: '已导入 1 / 1' }).waitFor();
  await sp.locator('dialog .lp-dialog-close').click();
  await sp.locator('dialog .lp-dialog-head h2').filter({ hasText: '上传论文材料' }).waitFor();
  const [multiChooser] = await Promise.all([
    sp.waitForEvent('filechooser'),
    sp.locator('dialog').getByRole('button', { name: '选择文件', exact: true }).click(),
  ]);
  await multiChooser.setFiles([
    { name: '额外一.txt', mimeType: 'text/plain', buffer: Buffer.from('extra-one') },
    { name: '额外二.txt', mimeType: 'text/plain', buffer: Buffer.from('extra-two') },
  ]);
  await sp.locator('dialog .lp-files li', { hasText: '额外一.txt' }).waitFor();
  await sp.locator('dialog .lp-files li', { hasText: '额外二.txt' }).waitFor();
  assert.equal(
    await sp.locator('dialog .lp-uploads li').count(),
    0,
    'completed uploads must not be listed twice',
  );
  assert.ok((await sp.locator('dialog .lp-file-group').count()) >= 2, 'files are grouped by category');
  for (const folder of [
    '01-论文材料',
    '02-原始数据',
    '03-处理后数据',
    '04-实验代码',
    '05-模型与参数',
    '06-实验结果',
    '07-投稿与录用材料',
    '08-其他材料',
  ])
    await chooseCategory(sp, folder);
  await chooseCategory(sp, '02-原始数据');
  const nestedDir = fs.mkdtempSync('r47-nested-');
  fs.mkdirSync(nestedDir + '/实验一');
  fs.writeFileSync(nestedDir + '/实验一/样本.csv', 'nested');
  const [folderChooser] = await Promise.all([
    sp.waitForEvent('filechooser'),
    sp.locator('dialog').getByRole('button', { name: '选择文件夹' }).click(),
  ]);
  await folderChooser.setFiles(nestedDir);
  await sp.locator('dialog .lp-files li', { hasText: '样本.csv' }).waitFor();
  fs.rmSync(nestedDir, { recursive: true });
  const nestedRow = sp.locator('dialog .lp-files li', { hasText: '样本.csv' }).first();
  assert.ok(
    !(await nestedRow.locator('.lp-file-name').innerText()).includes('02-原始数据'),
    'file row shortens repeated category path',
  );
  assert.ok(
    (await nestedRow.locator('.lp-file-full code').textContent()).includes('02-原始数据/'),
    'full path remains inspectable',
  );
  await fillReasons(sp, '理论研究无数据', '仅理论证明');
  await sp.locator('dialog .lp-dialog-body').evaluate((el) => {
    el.scrollTop = 0;
  });
  await sp.screenshot({ path: shots + '/r47-02-upload-light.png' });
  await nextConfirm(sp);
  await sp.screenshot({ path: shots + '/r47-02-confirm-light.png' });
  await sp.getByRole('button', { name: /显示更多/ }).waitFor();
  await sp.getByRole('button', { name: /显示更多/ }).click();
  assert.ok((await sp.locator('dialog .lp-file-row').count()) >= 7, 'confirm list can reveal all files');
  assert.equal(
    ((await sp.locator('dialog').innerText()).match(/材料总数/g) || []).length,
    1,
    'confirmation shows one overall total',
  );
  const submitGate = Promise.withResolvers();
  let submitExecutions = 0;
  await sp.route('**/papers/*/submit', async (route) => {
    submitExecutions += 1;
    await submitGate.promise;
    await route.continue();
  });
  const sb = sp.locator('dialog').getByRole('button', { name: /提交给|提交审核/ });
  await sb.click();
  assert.equal(await sb.isDisabled(), true, 'submit must disable while busy');
  submitGate.resolve();
  await sp.locator('dialog').waitFor({ state: 'detached' });
  assert.equal(submitExecutions, 1, 'submit must run once');
  await waitChip(sp, '待导师审核');
  assert.equal(await sp.getByRole('button', { name: '添加文件' }).count(), 0);
  console.log('desktop wizard submit PASS');

  const teacher = await login('advisor', false, 'light');
  const tp = teacher.page;
  // A failed profile read must not render student actions, nor leave a
  // half-initialised screen that only refreshes the wrong list.
  const profileGate = Promise.withResolvers();
  await tp.route(
    '**/api/v2/me',
    async (route) => {
      await profileGate.promise;
      await route.fulfill({ status: 503, json: { error: { message: '目录稍后可用' } } });
    },
    { times: 1 },
  );
  await tp.reload({ waitUntil: 'domcontentloaded' });
  await tp.getByText('正在读取账号信息…').waitFor();
  assert.equal(await tp.locator('.lp-tab').count(), 0);
  profileGate.resolve();
  await tp.getByText('目录稍后可用').waitFor();
  assert.equal(await tp.locator('.lp-tab').count(), 0);
  await tp.getByRole('button', { name: '重新读取账号' }).click();
  await tp.getByRole('button', { name: '待我审核' }).waitFor();
  await openPaper(tp, 'Desktop QA 论文');
  await tp.getByRole('button', { name: '退回意见' }).waitFor();
  await verifyPreview(tp, bytes, { scope: '.lp-detail', screenshot: shots + '/pdf-advisor.png' });
  await tp.getByRole('button', { name: '退回意见' }).click();
  await tp.locator('dialog textarea[name=reason]').fill('请补充图 3 原始数据。');
  await tp.locator('dialog').getByRole('button', { name: '确认' }).click();
  await tp.locator('dialog').waitFor({ state: 'detached' });
  await tp.locator('.lp-outcome').filter({ hasText: '已退回学生补交' }).waitFor();
  await tp.locator('.lp-detail').waitFor({ state: 'detached' });
  await teacher.ctx.close();

  await sp.reload({ waitUntil: 'domcontentloaded' });
  await sp.getByRole('button', { name: '我的论文' }).waitFor();
  await openPaper(sp, 'Desktop QA 论文');
  await sp.getByText('导师退回意见').waitFor();
  await sp.getByText('请补充图 3 原始数据。', { exact: true }).waitFor();
  await sp.getByRole('button', { name: '补交材料' }).click();
  await sp.locator('dialog .lp-dialog-head h2').filter({ hasText: '上传论文材料' }).waitFor();
  await addFile(sp, '补充数据.txt', 'supp');
  await fillReasons(sp, '理论研究无数据', '仅理论证明');
  await nextConfirm(sp);
  await submitWizard(sp);
  await waitChip(sp, '待导师审核');
  assert.equal(await sp.getByText('导师退回意见').count(), 0);

  const teacher2 = await login('advisor', false, 'light');
  const tp2 = teacher2.page;
  await tp2.getByRole('button', { name: '待我审核' }).waitFor();
  await openPaper(tp2, 'Desktop QA 论文');
  const approve = tp2.getByRole('button', { name: '确认通过', exact: true });
  const decision = tp2.getByRole('dialog', { name: '通过审核并归档？' });
  let approvals = 0;
  const { promise: allowed, resolve: allowApproval } = Promise.withResolvers();
  await tp2.route('**/papers/*/approve', async (route) => {
    approvals++;
    await allowed;
    await route.continue();
  });
  await approve.click();
  const summary = await decision.innerText();
  for (const text of ['Desktop QA 论文', 'Student One', '9 个文件', '不能再撤回或修改'])
    assert.ok(summary.includes(text), summary);
  await tp2.screenshot({ path: shots + '/teacher-approve.png' });
  await decision.getByRole('button', { name: '取消' }).click();
  await decision.waitFor({ state: 'detached' });
  await approve.click();
  await tp2.keyboard.press('Escape');
  await decision.waitFor({ state: 'detached' });
  assert.equal(approvals, 0, 'cancel and Escape do not submit a decision');
  await approve.click();
  const response = tp2.waitForResponse((r) => r.url().endsWith('/approve'));
  const confirm = decision.locator('button[type=submit]');
  await confirm.dblclick();
  assert.equal(await confirm.isDisabled(), true);
  await tp2.keyboard.press('Escape');
  assert.equal(await decision.getAttribute('aria-busy'), 'true');
  allowApproval();
  assert.equal((await response).status(), 200);
  await decision.waitFor({ state: 'detached' });
  assert.equal(approvals, 1, 'one approval delivered');
  await tp2.unroute('**/papers/*/approve');
  await tp2.locator('.lp-outcome').filter({ hasText: '等待归档' }).waitFor();
  await tp2.locator('.lp-detail').waitFor({ state: 'detached' });

  console.log('desktop return/supplement/approve PASS');
  await sp.goto(base + '/index.php/apps/lab_papers/', { waitUntil: 'domcontentloaded', timeout: 30000 });
  await sp.getByRole('button', { name: '我的论文' }).waitFor();
  const search = sp.locator('#lp-search');
  await search.click();
  await search.pressSequentially('abc');
  assert.equal(await search.inputValue(), 'abc');
  await search.fill('论文');
  assert.equal(await search.inputValue(), '论文');
  await sp.locator('.lp-item').first().waitFor();
  console.log('search abc/中文 PASS');
  await sp.locator('#lp-filter-button').click();
  await sp.locator('#lp-filter-fields select').nth(1).selectOption('failed');
  await sp.getByRole('button', { name: '查看全部', exact: true }).click();
  await sp.locator('.lp-item').first().waitFor();
  assert.equal(await sp.locator('#lp-search').inputValue(), '');
  assert.equal(await sp.locator('#lp-filter-button').getAttribute('aria-expanded'), 'false');
  console.log('reset empty filter PASS');
  // Admin export link
  const admin = await login('admin', false, 'light');
  const ap = admin.page;
  await ap.locator('.lp-export-menu summary').click();
  await ap.getByRole('button', { name: '导出台账' }).click();
  const dl = ap.getByRole('link', { name: '下载导出文件' });
  await dl.waitFor();
  assert.ok((await dl.getAttribute('href')).startsWith('/'));
  const [download] = await Promise.all([ap.waitForEvent('download'), dl.click()]);
  assert(fs.statSync(await download.path()).size > 0);
  console.log('admin export PASS');

  // Mobile wizard and direct detail/back.
  const mobile = await login('student', true, 'light');
  const mp = mobile.page;
  await mp.getByRole('button', { name: '新建论文' }).tap();
  await mp.locator('dialog textarea[name=title]').fill('Mobile QA 论文');
  await nextBasic(mp);
  await chooseCategory(mp, '01-论文材料');
  await addFile(mp, 'mobile.txt', 'mobile');
  await addFile(mp, filename, bytes);
  await verifyPreview(mp, bytes, { scope: 'dialog', screenshot: shots + '/pdf-mobile.png' });
  console.log('PDF preview, paging and exact downloads for student, advisor and mobile PASS');
  await fillReasons(mp, '理论研究无数据', '仅理论证明');
  await nextConfirm(mp);
  await submitWizard(mp);
  await waitChip(mp, '待导师审核');
  await mp.goto(base + '/index.php/apps/lab_papers/', { waitUntil: 'domcontentloaded', timeout: 30000 });
  await mp.getByRole('button', { name: '我的论文' }).waitFor();
  await openPaper(mp, 'Mobile QA 论文', true);
  assert.equal(await mp.locator('.lp-list-pane').isVisible(), false);
  await mp.getByRole('button', { name: /返回论文列表/ }).tap();
  assert.equal(await mp.locator('.lp-list-pane').isVisible(), true);
  await mp.screenshot({ path: shots + '/r47-02-mobile-detail.png' });
  console.log('mobile wizard/detail PASS');
  return { sctx: student.ctx, tpage: teacher2.page, admpage: admin.page, mobile };
}
module.exports = { review };
