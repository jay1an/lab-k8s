const assert = require('node:assert/strict');
const fs = require('node:fs');
const { samplePdf } = require('./preview.cjs');

async function measure(
  {
    shots,
    openPaper,
    waitChip,
    nextBasic,
    addFile,
    fillReasons,
    nextConfirm,
    submitWizard,
    openReview,
    newPageForApp,
    chooseCategory,
    ensureDarkTheme,
    setTheme,
  },
  { sctx, tpage },
) {
  // R49 layout: long author/DOI/project/notes and an empty venue, both roles,
  // every width and theme. Measure first, screenshot, assert afterwards.
  const layoutStudent = await newPageForApp(sctx);
  if (!(await ensureDarkTheme(layoutStudent)))
    throw new Error('R49 dark theme unavailable for student fixture');
  await layoutStudent.getByRole('button', { name: '新建论文' }).click();
  await layoutStudent.locator('dialog textarea[name=title]').fill('布局长字段验收论文');
  await layoutStudent
    .locator('dialog input[name=authors]')
    .fill('张三，李四，王五，赵六，钱七，孙八，周九，吴十，郑十一，王十二，冯十三，陈十四');
  await layoutStudent.locator('dialog select[name=publicationStatus]').selectOption('accepted');
  await layoutStudent.locator('dialog details.lp-more summary').click();
  await layoutStudent
    .locator('dialog input[name=doi]')
    .fill('10.12345/r49-long-doi-identifier-for-layout-regression-2026-0001');
  await layoutStudent
    .locator('dialog input[name=project]')
    .fill('LAB-R49-LAYOUT-2026-0001-EXTREMELY-LONG-PROJECT-NUMBER');
  await layoutStudent
    .locator('dialog textarea[name=notes]')
    .fill('第一行备注：长字段布局回归\n第二行备注：保留换行与断行\n第三行备注：空值同排');
  await nextBasic(layoutStudent);
  await chooseCategory(layoutStudent, '01-论文材料');
  await addFile(layoutStudent, 'layout.pdf', await samplePdf(layoutStudent));
  await fillReasons(layoutStudent, '理论研究无数据', '仅理论证明');
  await nextConfirm(layoutStudent);
  await submitWizard(layoutStudent);
  await waitChip(layoutStudent, '待导师审核');
  if (!(await ensureDarkTheme(tpage))) throw new Error('R49 dark theme unavailable for teacher fixture');
  await openReview(tpage);
  await openPaper(tpage, '布局长字段验收论文');
  async function measureMetaGrid(page) {
    return await page.evaluate(() => {
      const grid = document.querySelector('#lab-papers-r46 .lp-detail .lp-meta-grid');
      if (!grid) return { missing: true };
      const cells = [...grid.children]
        .filter((cell) => cell.querySelector('dt') && cell.querySelector('dd'))
        .map((cell, index) => {
          const dt = cell.querySelector('dt'),
            dd = cell.querySelector('dd');
          const cr = cell.getBoundingClientRect(),
            lr = dt.getBoundingClientRect(),
            vr = dd.getBoundingClientRect();
          return {
            index,
            label: dt.innerText.trim(),
            value: dd.innerText.trim(),
            cellTop: cr.top,
            cellLeft: cr.left,
            cellRight: cr.right,
            cellWidth: cr.width,
            labelTop: lr.top,
            labelLeft: lr.left,
            labelBottom: lr.bottom,
            valueTop: vr.top,
            valueLeft: vr.left,
            valueRight: vr.right,
            valueBottom: vr.bottom,
            valueWidth: vr.width,
            valueHeight: vr.height,
            valueOverflow: dd.scrollWidth - dd.clientWidth,
          };
        });
      const rows = [];
      cells.forEach((c) => {
        const row = rows.find((r) => Math.abs(r.top - c.cellTop) <= 2);
        if (row) row.cells.push(c);
        else rows.push({ top: c.cellTop, cells: [c] });
      });
      const rowStats = rows.map((r) => ({
        cells: r.cells.length,
        labelSpread: Math.max(...r.cells.map((c) => c.labelTop)) - Math.min(...r.cells.map((c) => c.labelTop)),
        valueSpread: Math.max(...r.cells.map((c) => c.valueTop)) - Math.min(...r.cells.map((c) => c.valueTop)),
        mixed: r.cells.some((c) => c.value === '—') && r.cells.some((c) => c.value !== '—'),
      }));
      const notes = cells.find((c) => c.label === '备注');
      const detail = document.querySelector('.lp-detail');
      return {
        missing: false,
        cells,
        rows: rowStats,
        leftDelta: Math.max(...cells.map((c) => Math.abs(c.valueLeft - c.labelLeft))),
        belowDelta: Math.min(...cells.map((c) => c.valueTop - c.labelBottom)),
        valueOverflow: Math.max(...cells.map((c) => c.valueOverflow)),
        gridOverflow: grid.scrollWidth - grid.clientWidth,
        detailOverflow: detail ? detail.scrollWidth - detail.clientWidth : 0,
        pageOverflow: document.documentElement.scrollWidth - innerWidth,
        notesHasNewline: Boolean(notes && notes.value.includes('\n')),
        cellWidths: [...new Set(cells.map((c) => Math.round(c.cellWidth)))],
        authorsHeight: cells.find((c) => c.label === '作者')?.valueHeight || 0,
        doiHeight: cells.find((c) => c.label === 'DOI')?.valueHeight || 0,
        projectHeight: cells.find((c) => c.label === '项目编号')?.valueHeight || 0,
        notesHeight: cells.find((c) => c.label === '备注')?.valueHeight || 0,
      };
    });
  }
  const layoutPrefix = 'r49';
  const layoutResults = [];
  for (const [role, page] of [
    ['student', layoutStudent],
    ['teacher', tpage],
  ]) {
    for (const width of [390, 1100, 1366, 1536, 1920]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 880 });
      for (const theme of ['light', 'dark']) {
        assert.equal(await setTheme(page, theme), true, 'R49 theme ' + theme + ' available');
        await page.locator('.lp-detail .lp-meta-grid').scrollIntoViewIfNeeded();
        const measured = await measureMetaGrid(page);
        const fileGaps = await page
          .locator('.lp-detail .lp-file-group')
          .first()
          .evaluate((group) => {
            function apart(left, right) {
              const a = group.querySelector(left).getBoundingClientRect(),
                b = group.querySelector(right).getBoundingClientRect();
              return Math.max(b.left - a.right, b.top - a.bottom);
            }
            return [
              apart('.lp-file-group-head strong', '.lp-file-group-head .lp-meta'),
              apart('.lp-file-name', '.lp-file-size'),
              apart('.lp-file-actions button', '.lp-file-actions a'),
            ];
          });
        assert(
          fileGaps.every((gap) => gap >= 3),
          role + ' ' + width + ' names, sizes and actions must be separated ' + fileGaps,
        );
        const rowBad = measured.rows.some((row) => row.labelSpread > 2 || row.valueSpread > 2);
        const bad =
          measured.missing ||
          measured.leftDelta > 2 ||
          rowBad ||
          measured.belowDelta < 0 ||
          measured.valueOverflow > 1 ||
          measured.gridOverflow > 1 ||
          measured.detailOverflow > 1 ||
          measured.pageOverflow > 1 ||
          !measured.notesHasNewline ||
          measured.authorsHeight < 28 ||
          measured.doiHeight < 28 ||
          measured.projectHeight < 28 ||
          measured.notesHeight < 28;
        layoutResults.push({ role, width, theme, measured, bad });
        await page.screenshot({
          path: shots + '/' + layoutPrefix + '-' + role + '-' + width + '-' + theme + '.png',
        });
      }
    }
  }
  fs.writeFileSync(shots + '/paper-layout.json', JSON.stringify(layoutResults, null, 2));
  const layoutFailures = layoutResults.filter((r) => r.bad).map((r) => r.role + '/' + r.width + '/' + r.theme);
  assert.deepEqual(layoutFailures, [], 'R49 layout failures: ' + layoutFailures.join(', '));
  assert.ok(
    layoutResults.some((r) => r.measured.rows.some((row) => row.mixed)),
    'R49 mixed empty/value rows covered',
  );
  await layoutStudent.close();
  console.log('R49 student/teacher detail layout PASS');
}
module.exports = { measure };
