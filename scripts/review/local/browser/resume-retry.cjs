// Exercise the same navigation in the local preview and live read-only
// verification. Retrying must not submit the failed checkpoint again.
const assert = require('node:assert/strict')

async function checkResumeRetry(page, source, failure) {
  const cause = {
    checkpoint_missing: /未找到.*断点/,
    checkpoint_invalid: /目录不完整/,
  }[failure]
  assert(cause, 'unexpected checkpoint failure')
  const retry = page.getByRole('link', { name: '重新选择断点', exact: true })
  await retry.waitFor()
  const target = '/lab/training/new?resume=' + source
  assert.equal(await retry.getAttribute('href'), target)
  const message = page.getByRole('alert').filter({ hasText: '断点' })
  await message.waitFor()
  assert.match(await message.innerText(), cause)
  await retry.click()
  await page.waitForURL(url => url.pathname + url.search === target)
  const auto = page.getByRole('button', { name: '自动查找', exact: true })
  assert.equal(await auto.getAttribute('aria-pressed'), 'true')
  assert.equal(await page.getByLabel('断点路径', { exact: true }).count(), 0)
}

module.exports = { checkResumeRetry }
