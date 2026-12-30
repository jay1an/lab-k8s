// Same browser cache for every page. Routing requests via Playwright would
// disable the very HTTP cache this transition test must exercise.
const assert = require('node:assert/strict')
const { createInterface } = require('node:readline')
const { launchPreview } = require('./launch.cjs')
const { openPapers } = require('./paper-login.cjs')

async function main() {
  const browser = await launchPreview({loopback: true})
  try {
    const context = await browser.newContext({ serviceWorkers: 'block' })
    const versions = new Map()
    for await (const line of createInterface({input: process.stdin})) {
      const { base, password, name } = JSON.parse(line)
      assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/)
      const page = await context.newPage()
      const errors = []
      page.on('pageerror', error => errors.push(error.name))
      page.setDefaultTimeout(18000)
      if (password) await openPapers(page, base, 'student', password)
      else await page.goto(base + '/index.php/apps/lab_papers/', {waitUntil: 'domcontentloaded'})
      await page.locator('.lp-item').first().waitFor()
      assert.deepEqual(errors, [])
      const assets = await page.evaluate(() =>
        performance.getEntriesByType('resource')
          .filter(entry => /\/lab_papers\/(js|css)\/r46\//.test(entry.name))
          .map(entry => [new URL(entry.name).search, entry.transferSize, new URL(entry.name).pathname.split('/').pop()]))
      console.error('Cache check', name, 'resources', assets.length, 'keys', new Set(assets.map(row => row[0])).size,
                    'cached', assets.filter(row => !row[1]).length)
      assert.ok(assets.some(([, , file]) => file === 'workspace.js'))
      assert.ok(assets.some(([, , file]) => file === 'workspace.css'))
      assert.ok(assets.some(([, , file]) => file === 'exports.js'))
      const keys = Object.fromEntries(assets.map(([suffix, , file]) => [file, suffix]))
      const key = keys['workspace.js']
      assert.ok(assets.every(([suffix]) => suffix === key))
      if (versions.has(name)) {
        assert.deepEqual(keys, versions.get(name))
        assert.ok(assets.every(([, bytes]) => bytes === 0), 'cache was not exercised')
      } else {
        assert.ok([...versions.values()].every(old => assets.every(([suffix, , file]) => old[file] !== suffix)), 'stale asset key')
        assert.ok(assets.every(([, bytes]) => bytes > 0), 'old and new files were mixed')
        versions.set(name, keys)
      }
      assert.match(key, /^\?v=[a-f0-9]{20}$/)
      assert.equal(await page.locator('#lp-export-notice').count(), 1)
      await page.getByRole('button', { name: '新建论文' }).click()
      await page.locator('dialog[open] textarea[name=title]').waitFor()
      assert.equal(await page.locator('dialog[open] [name=year]').count(), name === 'legacy' ? 1 : 0)
      assert.equal(assets.some(([, , file]) => file === 'decisions.js'), name !== 'legacy')
      for (const module of ['pdfreader.js', 'preview.js']) {
        assert.equal(assets.some(([, , file]) => file === module),
          name === 'candidate' || name === 'one module changed')
      }
      await page.close()
      process.stdout.write('ok\n')
    }
  } finally {
    process.stdin.destroy()
    await browser.close()
  }
}

main().catch(error => {
  console.error('Cache transition', error.name, error.code || '', error.stack?.match(/paper-cache\.cjs:\d+/)?.[0] || '')
  process.exitCode = 1
})
