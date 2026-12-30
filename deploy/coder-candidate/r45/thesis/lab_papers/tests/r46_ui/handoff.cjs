const assert = require('node:assert/strict');
const fs = require('node:fs');
const { join } = require('node:path');

const title = '模拟数据的四轮对照实验';
const advice =
  '请在备注中注明数据为模拟生成。请写明模拟数据的生成规则，附上代码运行所需的依赖版本，核对原始数据中的四个值与表格一致。';
const note = '模拟数据由 Python 3.12 标准库生成，按固定间隔取样。四轮结果已与表格逐项核对。';
const button = (page, name) => page.getByRole('button', { name, exact: true });
const files = [
  ['论文正文.pdf', 'sample manuscript'],
  ['模拟数据.csv', 'a,b\n1,2'],
  ['实验代码.py', 'print(1)'],
];

async function screenshot(page, shots, name) {
  await page.evaluate(() => document.fonts.ready);
  const overflow = await page.evaluate(() => {
    const panel =
      document.querySelector('dialog[open] .lp-dialog-body') || document.querySelector('#lab-papers-r46');
    return Math.max(panel.scrollWidth - panel.clientWidth, document.documentElement.scrollWidth - innerWidth);
  });
  assert(overflow <= 1, name + ' horizontal overflow ' + overflow);
  await page.screenshot({ path: join(shots, 'handoff-' + name + '.png'), animations: 'disabled' });
}

async function mixedFiles(page, { shots, nextBasic, nextConfirm }) {
  const dialog = page.locator('dialog');
  await button(page, '新建论文').click();
  await dialog.locator('textarea[name=title]').fill(title);
  await dialog.locator('input[name=authors]').fill('试用同学');
  await nextBasic(page);
  let uploads = 0;
  page.on('request', (r) => {
    if (r.url().endsWith('/files/init')) uploads++;
  });
  const choose = async () => {
    const [picker] = await Promise.all([
      page.waitForEvent('filechooser'),
      button(dialog, '选择文件').click(),
    ]);
    await picker.setFiles(
      files.map(([name, content]) => ({
        name,
        mimeType: 'application/octet-stream',
        buffer: Buffer.from(content),
      })),
    );
    await dialog.getByText('确认材料分类').waitFor();
  };
  await choose();
  await screenshot(page, shots, 'mobile-classify');
  assert.equal(await button(dialog, '显示更多').count(), 0);
  const values = () =>
    dialog.locator('.lp-class-list select').evaluateAll((rows) => rows.map((row) => row.value));
  assert.deepEqual(await values(), ['01-论文材料', '02-原始数据', '04-实验代码']);
  await dialog.locator('.lp-classification > label select').selectOption('06-实验结果');
  assert.deepEqual(await values(), Array(3).fill('06-实验结果'));
  await button(dialog, '取消').click();
  await choose();
  assert.equal(uploads, 0, 'no uploads before confirmation');
  await dialog.locator('.lp-class-list select').nth(1).selectOption('03-处理后数据');
  await button(dialog, '上传 3 个文件').click();
  const category = dialog.getByLabel('模拟数据.csv 的材料分类');
  await dialog.locator('.lp-files .lp-file-row').nth(2).waitFor();
  assert.equal(await category.inputValue(), '03-处理后数据');
  await category.selectOption('02-原始数据');
  await dialog
    .locator('.lp-file-group')
    .filter({ has: page.locator('.lp-file-group-head strong', { hasText: '原始数据' }) })
    .getByText('模拟数据.csv', { exact: true })
    .waitFor();
  await dialog.locator('.lp-file-category select:enabled').nth(1).scrollIntoViewIfNeeded();
  assert.equal(uploads, 3, 'a category change must not re-upload the file');
  await screenshot(page, shots, 'mobile-files');
  await nextConfirm(page);
}

async function disconnectAfterWrite(route) {
  const reply = await route.fetch({ maxRetries: 0, maxRedirects: 0 });
  assert.equal(reply.status(), 200);
  await reply.dispose();
  await route.abort('connectionreset');
}

async function focus(page) {
  const response = page.waitForResponse((r) => r.url().includes('watch=1') && r.status() === 200);
  await page.bringToFront();
  await page.evaluate(() => {
    window.dispatchEvent(new Event('focus'));
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await response;
}

async function viewerChange(page, actions) {
  // A different tab can sign in as another user. Simulate only that change
  // in the next read-only response, keeping the same disposable accounts.
  await button(page, '退回意见').click();
  const privateText = '未提交的意见仅保留在本窗口';
  await page.locator('dialog textarea[name=reason]').fill(privateText);
  await page.route(
    /\/papers\?[^#]*watch=1(?:&|$)/,
    async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      assert.ok(json.data.viewer);
      json.data.viewer = 'different-viewer';
      await route.fulfill({ response, json });
    },
    { times: 1 },
  );
  const reload = page.waitForEvent('domcontentloaded');
  await focus(page);
  await reload;
  await actions.openPaper(page, title);
  assert.equal(await page.locator('dialog textarea[name=reason]').count(), 0);
  assert(!(await page.locator('body').innerText()).includes(privateText));
}

async function interruptedReturn(page, shots) {
  const dialog = page.locator('dialog');
  await button(page, '退回意见').click();
  const field = dialog.locator('textarea[name=reason]');
  assert.equal(await field.inputValue(), '', 'previous feedback carried over after viewer change');
  await field.fill(advice);
  let attempts = 0;
  const returns = '**/papers/*/return';
  await page.route(returns, async (route) => {
    attempts++;
    if (attempts === 1) return route.abort('connectionreset');
    return disconnectAfterWrite(route);
  });
  const check = '**/papers/*';
  await page.route(check, (route) => route.abort('connectionreset'), { times: 1 });
  await button(dialog, '确认').click();
  await button(dialog, '重新核对').waitFor();
  assert.equal(await field.inputValue(), advice);
  assert.equal(await field.isEditable(), false);
  await screenshot(page, shots, 'offline');
  await button(dialog, '重新核对').click();
  await dialog.getByText(/仍是原状态/).waitFor();
  assert.equal(attempts, 1, 'checking a result must not retry the POST');
  assert.equal(await field.inputValue(), advice);
  assert.equal(await field.isEditable(), true);
  await button(dialog, '确认').click();
  await page.locator('.lp-outcome').filter({ hasText: '已退回学生补交' }).waitFor();
  assert.equal(attempts, 2, 'lost response resulted in a replay');
  await page.unroute(returns);
  assert.equal(await page.locator('.lp-detail').count(), 0);
}

async function amend(page, actions) {
  const dialog = page.locator('dialog');
  await focus(page);
  await page.locator('.lp-return-reason').getByText(advice).waitFor();
  await screenshot(page, actions.shots, 'returned');
  await button(page, '编辑基本信息').click();
  await dialog.locator('.lp-edit-feedback').getByText(advice).waitFor();
  await dialog.locator('textarea[name=notes]').fill(note);
  const feedback = await dialog.locator('.lp-edit-feedback').boundingBox();
  const bounds = await dialog.locator('.lp-dialog-body').boundingBox();
  assert(feedback.y >= bounds.y - 1, 'advice scrolled out of view while editing notes');
  await screenshot(page, actions.shots, 'edit');
  await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/save') && r.status() === 200),
    button(dialog, '保存修改').click(),
  ]);
  await button(dialog, '取消').click();
  await page.locator('.lp-chip-state').filter({ hasText: '待补交' }).waitFor();
  await button(page, '补交材料').click();
  await dialog.locator('.lp-edit-feedback').getByText(advice).waitFor();
  await actions.nextConfirm(page);
  await actions.submitWizard(page);
  await actions.waitChip(page, '待导师审核');
}

async function conflict(s, t, actions) {
  // The author withdraws while the advisor is typing. Do not apply an
  // opinion to a different revision or throw it away on a conflict.
  await button(s, '继续编辑并提交').click();
  await actions.nextBasic(s);
  await actions.nextConfirm(s);
  await actions.submitWizard(s);
  await actions.waitChip(s, '待导师审核');
  await focus(t);
  await actions.openPaper(t, title);
  await button(t, '退回意见').click();
  const field = t.locator('dialog textarea[name=reason]');
  await field.fill(advice);
  await button(s, '撤回并编辑').click();
  await button(s.locator('dialog'), '确认撤回并编辑').click();
  await s.locator('dialog textarea[name=title]').waitFor();
  await focus(t);
  await t.locator('.lp-version-notice').waitFor();
  assert.equal(await field.inputValue(), advice);
  await button(t.locator('dialog'), '确认').click();
  await t
    .locator('dialog')
    .getByText(/请复制意见/)
    .waitFor();
  assert.equal(await field.inputValue(), advice);
  assert(await button(t.locator('dialog'), '确认').isDisabled());
  await t.locator('.lp-detail').waitFor({ state: 'detached' });
  t.once('dialog', (alert) => alert.accept());
  await button(t.locator('dialog'), '关闭窗口').click();
  await button(s.locator('dialog'), '取消').click();
  await actions.waitChip(s, '草稿');
}

async function handoff(actions) {
  const { shots, login, openPaper, submitWizard, waitChip } = actions;
  const student = await login('student', true, 'dark');
  const teacher = await login('advisor', false, 'light');
  const s = student.page,
    t = teacher.page;
  await s.setViewportSize({ width: 375, height: 667 });
  await t.setViewportSize({ width: 1280, height: 720 });
  await mixedFiles(s, actions);
  let submissions = 0;
  s.on('request', (r) => {
    if (r.url().endsWith('/submit')) submissions++;
  });
  await s.route('**/papers/*/submit', (route) => route.abort('connectionreset'), { times: 1 });
  await button(s.locator('dialog'), '提交审核').click();
  await s.locator('.lp-wizard-error').filter({ hasText: '仍是原状态' }).waitFor();
  assert.equal(submissions, 1, 'student write retried before confirmation');
  await s.route('**/papers/*/submit', disconnectAfterWrite, { times: 1 });
  await submitWizard(s);
  await waitChip(s, '待导师审核');
  assert.equal(submissions, 2, 'student receipt recovery must be read-only');
  // Keep the existing advisor page visible. No forced refresh or navigation.
  await t.locator('.lp-item-title', { hasText: title }).waitFor({ timeout: 30000 });
  await openPaper(t, title);
  for (const [name, content] of files) {
    const row = t.locator('.lp-files li', { hasText: name });
    const [download] = await Promise.all([
      t.waitForEvent('download'),
      row.getByRole('link', { name: '下载' }).click(),
    ]);
    assert.equal(fs.readFileSync(await download.path(), 'utf8'), content);
  }
  await viewerChange(t, actions);
  await interruptedReturn(t, shots);
  await s.setViewportSize({ width: 390, height: 844 });
  await amend(s, actions);
  await focus(t);
  await openPaper(t, title);
  await t.locator('.lp-recheck').getByText(advice).waitFor();
  const change = t.locator('.lp-changes').getByText(note);
  await change.waitFor();
  const approve = button(t, '确认通过');
  assert((await change.boundingBox()).y < (await approve.boundingBox()).y);
  assert((await change.boundingBox()).y < 720, 'changed note not visible at review start');
  await screenshot(t, shots, 'review');
  await button(t, '退回意见').click();
  assert.equal(
    await t.locator('dialog textarea[name=reason]').inputValue(),
    '',
    'a previous opinion was retained',
  );
  await t.locator('dialog textarea[name=reason]').fill('再次核对');
  await button(t.locator('dialog'), '确认').click();
  await t.locator('.lp-outcome').filter({ hasText: '已退回学生补交' }).waitFor();
  await focus(s);
  await button(s, '结束本次送审').click();
  await button(s.locator('dialog'), '继续补交').click();
  await button(s, '结束本次送审').click();
  await button(s.locator('dialog'), '确认结束送审').click();
  await waitChip(s, '草稿');
  await s
    .locator('.lp-history')
    .getByText(/结束本次送审/)
    .waitFor();
  assert.equal(await s.locator('.lp-detail .lp-files li').count(), files.length);
  await conflict(s, t, actions);
  await student.ctx.close();
  await teacher.ctx.close();
  console.log(
    'PASS mixed files, handoff, offline check, lost receipts, resubmission diff and explicit finish',
  );
}
module.exports = { handoff };
