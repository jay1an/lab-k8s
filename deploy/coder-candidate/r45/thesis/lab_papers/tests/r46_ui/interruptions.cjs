const assert = require('node:assert/strict');

async function interruptions({
  login,
  openPaper,
  waitChip,
  nextBasic,
  addFile,
  fillReasons,
  nextConfirm,
  submitWizard,
  chooseCategory,
}) {
  // R46 regression: failed init survives refresh, blocks confirm, and can be reselected.
  const qs = await login('student', false, 'light');
  const qp = qs.page;
  let abortName = '',
    abortChunk = false;
  await qs.ctx.route('**/files/init', (route) => {
    const body = route.request().postData() || '';
    if (abortName && body.includes(abortName)) {
      abortName = '';
      route.abort('failed');
    } else route.continue();
  });
  await qs.ctx.route('**/files/chunk*', (route) => {
    if (abortChunk) {
      abortChunk = false;
      route.abort('failed');
      return;
    }
    route.continue();
  });
  await qp.getByRole('button', { name: '新建论文' }).click();
  await qp.locator('dialog textarea[name=title]').fill('Queue QA 论文');
  await nextBasic(qp);
  await chooseCategory(qp, '01-论文材料');
  await addFile(qp, '正文.txt', 'body');
  abortChunk = true;
  const [chunkChooser] = await Promise.all([
    qp.waitForEvent('filechooser'),
    qp.locator('dialog').getByRole('button', { name: '选择文件', exact: true }).click(),
  ]);
  await chunkChooser.setFiles({ name: '分片.txt', mimeType: 'text/plain', buffer: Buffer.from('chunk') });
  const chunkRow = qp.locator('dialog .lp-uploads li', { hasText: '分片.txt' });
  await chunkRow.filter({ hasText: '上传失败' }).waitFor();
  await chunkRow.getByRole('button', { name: '重试' }).click();
  await qp.locator('dialog .lp-files li', { hasText: '分片.txt' }).waitFor();
  abortName = '放弃附件.txt';
  const [abandonChooser] = await Promise.all([
    qp.waitForEvent('filechooser'),
    qp.locator('dialog').getByRole('button', { name: '选择文件', exact: true }).click(),
  ]);
  await abandonChooser.setFiles({
    name: '放弃附件.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('abandon'),
  });
  const abandonRow = qp.locator('dialog .lp-uploads li', { hasText: '放弃附件.txt' });
  await abandonRow.filter({ hasText: '上传失败' }).waitFor();
  qp.once('dialog', (d) => d.accept());
  await abandonRow.getByRole('button', { name: '放弃' }).click();
  await abandonRow.waitFor({ state: 'detached' });
  abortName = '失败附件.txt';
  const [qchooser] = await Promise.all([
    qp.waitForEvent('filechooser'),
    qp.locator('dialog').getByRole('button', { name: '选择文件', exact: true }).click(),
  ]);
  await qchooser.setFiles({ name: '失败附件.txt', mimeType: 'text/plain', buffer: Buffer.from('failed') });
  await qp
    .locator('dialog .lp-uploads li', { hasText: '失败附件.txt' })
    .filter({ hasText: '上传失败' })
    .waitFor();
  assert.ok(
    (await qp.locator('dialog .lp-save-status').innerText()).includes('附件上传失败'),
    'failed upload must not be shown as fully saved',
  );
  assert.ok((await qp.locator('dialog .lp-save-status').innerText()).includes('未全部保存'));
  qp.once('dialog', (d) => d.accept());
  await qp.locator('dialog .lp-dialog-close').click();
  await qp.locator('dialog').waitFor({ state: 'detached' });
  await qp.reload({ waitUntil: 'domcontentloaded' });
  await qp.getByRole('button', { name: '我的论文' }).waitFor();
  await openPaper(qp, 'Queue QA 论文');
  await qp.getByRole('button', { name: '继续编辑并提交' }).click();
  await nextBasic(qp);
  const qrow = qp.locator('dialog .lp-uploads li', { hasText: '失败附件.txt' });
  await qrow.filter({ hasText: '待恢复' }).waitFor();
  await qp.locator('dialog').getByRole('button', { name: '下一步，核对材料' }).click();
  await qp.locator('dialog .lp-banner-error').waitFor();
  const [qchooser2] = await Promise.all([
    qp.waitForEvent('filechooser'),
    qrow.getByRole('button', { name: '重新选择文件' }).click(),
  ]);
  await qchooser2.setFiles({ name: '失败附件.txt', mimeType: 'text/plain', buffer: Buffer.from('failed') });
  await qp.locator('dialog .lp-files li', { hasText: '失败附件.txt' }).waitFor();
  await fillReasons(qp, '理论研究无数据', '仅理论证明');
  await nextConfirm(qp);
  await submitWizard(qp);
  await waitChip(qp, '待导师审核');
  const qt = await login('advisor', false, 'light');
  const qtp = qt.page;
  await qtp.getByRole('button', { name: '待我审核' }).waitFor();
  await openPaper(qtp, 'Queue QA 论文');
  await qtp.locator('.lp-files li', { hasText: '失败附件.txt' }).waitFor();
  await qt.ctx.close();
  await qs.ctx.close();
  console.log('refresh/reselect queue PASS');

  // Published paper requires a date only when status is published.
  const pub = await login('student', false, 'light');
  const pp = pub.page;
  await pp.getByRole('button', { name: '新建论文' }).click();
  await pp.locator('dialog textarea[name=title]').fill('Published QA');
  assert.equal(
    await pp.locator('dialog input[name=publishedAt]').count(),
    0,
    'planned submission hides publication date',
  );
  await pp.locator('dialog select[name=publicationStatus]').selectOption('published');
  await pp.locator('dialog input[name=publishedAt]').waitFor();
  await pp.locator('dialog').getByRole('button', { name: '下一步，上传材料' }).click();
  await pp.locator('dialog .lp-banner-error').waitFor();
  assert.ok((await pp.locator('dialog .lp-banner-error').innerText()).includes('发表日期'));
  await pp.locator('dialog input[name=publishedAt]').fill('2025-06-01');
  await pp.locator('dialog select[name=publicationStatus]').selectOption('planned');
  assert.equal(
    await pp.locator('dialog input[name=publishedAt]').count(),
    0,
    'date hidden again without losing value',
  );
  await pp.locator('dialog select[name=publicationStatus]').selectOption('published');
  assert.equal(
    await pp.locator('dialog input[name=publishedAt]').inputValue(),
    '2025-06-01',
    'switching status preserves publication date',
  );
  await pp.locator('dialog').getByRole('button', { name: '下一步，上传材料' }).click();
  await pp.locator('dialog .lp-dialog-head h2').filter({ hasText: '上传论文材料' }).waitFor();
  await pp.locator('dialog .lp-dialog-close').click();
  await pp.locator('dialog').waitFor({ state: 'detached' });
  await pub.ctx.close();
  console.log('published date validation PASS');
}
module.exports = { interruptions };
