const assert = require('node:assert/strict');

// Contexts keep separate cookies, while sharing the single local Chromium process.
// No fixture can follow an external portal link.
function fixtures(browser, base, passwords, shots) {
  const origin = new URL(base).origin;
  async function openContext(mobile, colorScheme) {
    const ctx = await browser.newContext({
      viewport: mobile ? { width: 390, height: 844 } : { width: 1366, height: 880 },
      hasTouch: Boolean(mobile),
      isMobile: Boolean(mobile),
      colorScheme: colorScheme || 'light',
      serviceWorkers: 'block',
    });
    await ctx.route('**/*', (r) => {
      const u = new URL(r.request().url());
      const blocked =
        /\/(cron\.php|apps\/(notifications|recommendations|user_status|dashboard|settings|contactsmenu)|ocs\/v2\.php\/apps\/(notifications|recommendations|user_status)|index\.php\/contactsmenu)/.test(
          u.pathname,
        );
      return u.origin === origin && !blocked ? r.continue() : r.abort();
    });
    return ctx;
  }
  async function login(user, mobile, colorScheme) {
    const ctx = await openContext(mobile, colorScheme);
    const page = await ctx.newPage();
    page.setDefaultTimeout(15000);
    await page.goto(base + '/login', { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.locator('input[name=user]').fill(user);
    await page.locator('input[name=password]').fill(passwords[user]);
    await page.locator('button[type=submit]').click();
    await page.waitForFunction(() => !window.location.pathname.startsWith('/login'), null, { timeout: 30000 });
    await page.goto(base + '/index.php/apps/lab_papers/', { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.getByRole('heading', { name: '论文归档' }).waitFor();
    await settleList(page);
    if (user === 'advisor') {
      assert.equal(await page.getByRole('button', { name: '我的论文' }).count(), 0);
      assert.equal(await page.getByRole('button', { name: '待我审核' }).getAttribute('aria-pressed'), 'true');
    }
    return { ctx, page };
  }
  async function openPaper(page, title, touch) {
    await page.getByText(title, { exact: true }).first().waitFor();
    await page.locator('.lp-item').first().waitFor();
    const titles = await page.locator('.lp-item-title').allTextContents();
    const index = titles.indexOf(title);
    assert(index >= 0, 'paper not found ' + title);
    const item = page.locator('.lp-item').nth(index);
    if (touch) await item.tap();
    else await item.click();
    await page.locator('#lab-papers-r46.lp-has-detail').waitFor();
  }
  async function waitChip(page, needle) {
    await page.locator('.lp-chip-state').filter({ hasText: needle }).first().waitFor({ timeout: 20000 });
  }
  async function portalMenu(page) {
    await page.getByRole('button', { name: 'Open apps menu', exact: true }).click();
    const link = page.getByText('返回实验室门户', { exact: true });
    await link.waitFor();
    const [response] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/index.php/apps/portal_link/')),
      link.click(),
    ]);
    assert.equal(response.status(), 303);
    assert.equal(response.headers()['location'], 'https://coder.lab.apple1ab.site/lab/');
  }
  async function nextBasic(page) {
    await page.locator('dialog').getByRole('button', { name: '下一步，上传材料' }).click();
    await page.locator('dialog .lp-dialog-head h2').filter({ hasText: '上传论文材料' }).waitFor();
  }
  async function addFile(page, name, content, button) {
    const [chooser] = await Promise.all([
      page.waitForEvent('filechooser'),
      page
        .locator('dialog')
        .getByRole('button', { name: button || '选择文件', exact: true })
        .click(),
    ]);
    await chooser.setFiles({ name, mimeType: 'text/plain', buffer: Buffer.from(content) });
    await page.locator('dialog .lp-files li', { hasText: name }).last().waitFor();
  }
  async function fillReasons(page, dataReason, codeReason) {
    const closed = page.locator('dialog details.lp-reasons:not([open]) > summary');
    if (await closed.count()) await closed.click();
    const d = page.locator('dialog #lp-missing-data');
    if (await d.count()) await d.fill(dataReason);
    const c = page.locator('dialog #lp-missing-code');
    if (await c.count()) await c.fill(codeReason);
  }
  async function nextConfirm(page) {
    await page.locator('dialog').getByRole('button', { name: '下一步，核对材料' }).click();
    await page.locator('dialog .lp-dialog-head h2').filter({ hasText: '确认送审' }).waitFor();
  }
  async function submitWizard(page) {
    const btn = page.locator('dialog').getByRole('button', { name: /提交给|提交审核/ });
    await btn.click();
    await page.locator('dialog').waitFor({ state: 'detached' });
  }
  async function settleList(page) {
    await page.locator('#lab-papers-r46 .lp-refresh:enabled').waitFor();
    await page.locator('.lp-list-pane,.lp-no-items').first().waitFor();
    if (await page.locator('.lp-no-items').count()) {
      assert.equal(
        await page.locator('.lp-list-pane, .lp-detail-pane, #lp-filter-button').count(),
        0,
        'empty state hides list and filters',
      );
    }
  }
  async function openReview(page) {
    await page.getByRole('button', { name: '我的学生' }).click();
    await page.getByRole('region', { name: '我的学生' }).getByText('Student One', { exact: true }).waitFor();
    const response = page.waitForResponse(
      (r) => r.url().includes('/papers?') && r.url().includes('scope=review'),
    );
    await page.getByRole('button', { name: '待我审核' }).click();
    await response;
    await settleList(page);
  }
  async function newPaperToConfirm(page, title) {
    await newPaperToStep2(page, title);
    await nextConfirm(page);
  }
  async function newPaperToStep2(page, title) {
    await page.getByRole('button', { name: '新建论文' }).click();
    await page.locator('dialog textarea[name=title]').fill(title);
    await nextBasic(page);
    await chooseCategory(page, '01-论文材料');
    await addFile(page, '正文.txt', 'paper');
    await fillReasons(page, '理论研究无数据', '仅理论证明');
  }
  async function newTabForPaper(ctx, title) {
    const page = await newPageForApp(ctx);
    await openPaper(page, title);
    return page;
  }
  async function newPageForApp(ctx) {
    const page = await ctx.newPage();
    page.setDefaultTimeout(15000);
    await page.goto(base + '/index.php/apps/lab_papers/', { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.getByRole('button', { name: '我的论文' }).waitFor();
    return page;
  }
  async function chooseCategory(page, folder) {
    const primary = { '01-论文材料': '论文正文', '02-原始数据': '原始数据', '04-实验代码': '实验代码' };
    const label = primary[folder] || '补充材料';
    await page.locator('dialog .lp-category').filter({ hasText: label }).click();
    if (!primary[folder]) await page.getByLabel('补充材料类别').selectOption(folder);
  }
  async function ensureDarkTheme(page) {
    return setTheme(page, 'dark');
  }
  async function setTheme(page, theme) {
    await page.emulateMedia({ colorScheme: theme });
    await page.waitForFunction((expected) => {
      const color = getComputedStyle(document.querySelector('#lab-papers-r46')).backgroundColor;
      const values = color.match(/\d+/g);
      return values && Number(values[0]) < 128 === expected;
    }, theme === 'dark');
    return true;
  }

  return {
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
    settleList,
    openReview,
    newPaperToConfirm,
    newPaperToStep2,
    newTabForPaper,
    newPageForApp,
    chooseCategory,
    ensureDarkTheme,
    setTheme,
  };
}
module.exports = { fixtures };
