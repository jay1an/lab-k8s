const assert = require('node:assert/strict');

async function visual({
  shots,
  login,
  nextBasic,
  addFile,
  fillReasons,
  nextConfirm,
  chooseCategory,
  setTheme,
}) {
  async function assertDialogLayout(page, label) {
    const info = await page.evaluate(() => {
      const d = document.querySelector('.lp-dialog');
      if (!d) return { missing: true };
      const r = d.getBoundingClientRect();
      const close = d.querySelector('.lp-dialog-close');
      const cr = close ? close.getBoundingClientRect() : null;
      const buttons = [...d.querySelectorAll('.lp-dialog-footer button')];
      const last = buttons.length ? buttons[buttons.length - 1].getBoundingClientRect() : null;
      const labels = [...d.querySelectorAll('.lp-form label')]
        .map((l) => {
          const c = l.querySelector('input,select,textarea');
          if (!c || !l.getClientRects().length) return null;
          const lr = l.getBoundingClientRect(),
            cr2 = c.getBoundingClientRect();
          return { gap: cr2.top - lr.top, visible: cr2.width > 0 && cr2.height > 0 };
        })
        .filter(Boolean);
      const steps = [...d.querySelectorAll('.lp-step')].map((s) => s.getBoundingClientRect());
      let stepOverlap = false;
      for (let i = 0; i < steps.length; i++)
        for (let j = i + 1; j < steps.length; j++) {
          const a = steps[i],
            b = steps[j];
          if (!(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top))
            stepOverlap = true;
        }
      const narrow = window.matchMedia('(max-width: 800px)').matches;
      const rows = [...d.querySelectorAll('.lp-file-row')]
        .map((row) => {
          const main = row.querySelector('.lp-file-main');
          const actions = row.querySelector('.lp-file-actions');
          if (!main || !actions) return null;
          const mr = main.getBoundingClientRect(),
            ar = actions.getBoundingClientRect();
          return { below: ar.top >= mr.bottom - 1 };
        })
        .filter(Boolean);
      return {
        missing: false,
        iw: innerWidth,
        ih: innerHeight,
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        dialogOverflow: d.scrollWidth - d.clientWidth,
        left: r.left,
        right: r.right,
        top: r.top,
        bottom: r.bottom,
        closeInside: cr
          ? cr.left >= r.left && cr.right <= r.right && cr.top >= r.top && cr.bottom <= r.bottom
          : false,
        footerInside: last
          ? last.left >= 0 && last.right <= innerWidth && last.top >= 0 && last.bottom <= innerHeight
          : false,
        footerVisible: last ? last.width > 0 && last.height > 0 : false,
        labelBad: labels.filter((x) => !x.visible || x.gap < 8).length,
        stepOverlap,
        fileActionsOk: !narrow || rows.every((x) => x.below),
      };
    });
    assert.equal(info.missing, false, label + ': dialog missing');
    assert.ok(info.docOverflow <= 1, label + ': document horizontal overflow ' + info.docOverflow);
    assert.ok(info.dialogOverflow <= 1, label + ': dialog horizontal overflow ' + info.dialogOverflow);
    assert.ok(info.left >= -1 && info.right <= info.iw + 1, label + ': dialog outside viewport');
    assert.ok(info.closeInside, label + ': close button not reachable');
    assert.ok(info.footerInside && info.footerVisible, label + ': footer action not reachable');
    assert.equal(info.labelBad, 0, label + ': label/control overlap');
    assert.equal(info.stepOverlap, false, label + ': stepper labels overlap');
    assert.equal(info.fileActionsOk, true, label + ': narrow file actions are not grouped below the name');
  }
  async function visualFlow(theme, mobile, prefix, title) {
    const who = await login('student', mobile, theme);
    const page = who.page;
    await setTheme(page, theme);
    await page.getByRole('button', { name: '新建论文' }).click();
    await page.locator('dialog textarea[name=title]').fill(title);
    await page.locator('dialog input[name=authors]').fill('陈一宁，林知远');
    assert.equal(
      await page.locator('dialog input[name=publishedAt]').count(),
      0,
      'planned submission has no publication date',
    );
    await assertDialogLayout(page, prefix + ' basic');
    await page.screenshot({ path: shots + '/' + prefix + '-basic.png' });
    await nextBasic(page);
    assert.equal(
      (await page.locator('dialog .lp-step-check').first().innerText()).trim(),
      '',
      'completed step uses a non-font check',
    );
    await chooseCategory(page, '01-论文材料');
    await addFile(page, '论文.txt', 'paper');
    await chooseCategory(page, '08-其他材料');
    await addFile(page, 'a'.repeat(64) + '.txt', 'long-name');
    await page.locator('dialog').getByRole('button', { name: '下一步，核对材料' }).click();
    await page.locator('dialog .lp-banner-error').waitFor();
    await fillReasons(page, '理论研究无数据', '仅理论证明');
    const contrast = await page
      .locator('dialog .lp-btn-danger')
      .first()
      .evaluate((button) => {
        const rgb = (css) => css.match(/[\d.]+/g).map(Number);
        const luminance = (channels) =>
          channels
            .slice(0, 3)
            .map((x) => x / 255)
            .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
            .reduce((l, c, i) => l + c * [0.2126, 0.7152, 0.0722][i], 0);
        const layers = [];
        let background = [255, 255, 255];
        for (let element = button; element; element = element.parentElement) {
          const [r, g, b, alpha = 1] = rgb(getComputedStyle(element).backgroundColor);
          layers.push({ color: [r, g, b], alpha });
          if (alpha === 1) break;
        }
        for (const { color, alpha } of layers.reverse())
          background = color.map((c, i) => alpha * c + (1 - alpha) * background[i]);
        const [low, high] = [luminance(background), luminance(rgb(getComputedStyle(button).color))].sort(
          (a, b) => a - b,
        );
        return (high + 0.05) / (low + 0.05);
      });
    assert.ok(contrast >= 4.5, theme + ' delete text contrast ' + contrast);

    await assertDialogLayout(page, prefix + ' upload');
    await page.locator('dialog .lp-dialog-body').evaluate((el) => {
      el.scrollTop = 0;
    });
    await page.screenshot({ path: shots + '/' + prefix + '-upload.png' });
    await nextConfirm(page);
    await assertDialogLayout(page, prefix + ' confirm');
    await page.screenshot({ path: shots + '/' + prefix + '-confirm.png' });
    if (mobile) {
      await page.setViewportSize({ width: 390, height: 640 });
      await assertDialogLayout(page, prefix + ' confirm short');
      await page.screenshot({ path: shots + '/' + prefix + '-confirm-short.png' });
    }
    await page.locator('dialog .lp-dialog-close').click();
    await page.locator('dialog').waitFor({ state: 'detached' });
    await who.ctx.close();
  }
  // Local isolated layout and interaction matrix.
  {
    for (const theme of ['light', 'dark'])
      for (const mobile of [false, true]) {
        await visualFlow(
          theme,
          mobile,
          'r48-' + theme + '-' + (mobile ? 'mobile' : 'desktop'),
          '面向复杂场景的多模态目标检测研究——长标题换行与窄屏检查',
        );
      }
  }
}
module.exports = { visual };
