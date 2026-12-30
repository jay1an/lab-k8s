// These scenarios share one disposable Nextcloud. The review and upload
// scenarios create the records used by the later concurrency and withdrawal checks.
const { launchPreview } = require('../../../../../../../scripts/review/local/browser/launch.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { fixtures } = require('./fixtures.cjs');
const { review } = require('./review.cjs');
const { visual } = require('./visual.cjs');
const { interruptions } = require('./interruptions.cjs');
const { concurrent } = require('./concurrent.cjs');
const { handoff } = require('./handoff.cjs');
const { names } = require('./names.cjs');
const { drafts } = require('./drafts.cjs');
const { withdraw } = require('./withdraw.cjs');
const { measure } = require('./measure.cjs');
const { base, passwords } = JSON.parse(fs.readFileSync(0, 'utf8'));
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
(async () => {
  const shots = process.argv[2];
  fs.mkdirSync(shots, { recursive: true });

  const browser = await launchPreview({ loopback: true });
  try {
    const actions = fixtures(browser, base, passwords, shots);
    const sessions = await review(actions);
    await visual(actions);
    await interruptions(actions);
    await concurrent(actions, sessions);
    await drafts(actions, sessions);
    await withdraw(actions, sessions);
    await measure(actions, sessions);
    await names(actions);
    await handoff(actions);
  } catch (error) {
    const pages = browser.contexts().flatMap((c) => c.pages());
    for (const [i, page] of pages.entries()) {
      if (!page.isClosed() && page.url().includes('/apps/lab_papers/')) {
        await page.screenshot({ path: shots + '/failure-' + i + '.png', timeout: 3000 }).catch(() => {});
      }
    }
    throw error;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e.stack);
  process.exitCode = 1;
});
