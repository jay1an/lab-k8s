// The three guides and the switchable preview must also work offline.
const assert = require('node:assert/strict')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const { launchPreview, checkChinese } = require('../local/browser/launch.cjs')

const [, , folder, count, books] = process.argv
const source = (file) => pathToFileURL(path.join(folder, file + '.html')).href

async function checkGuide(page, name, pages) {
  await page.goto(source(name))
  await checkChinese(page)
  await page.evaluate(() => Promise.all(Array.from(document.images, (i) => i.decode())))
  assert.equal(await page.locator('article').count(), pages)
  const widths = [320, 375, 390, 600, 601, 730, 731, 768, 1360]
  for (const width of widths) {
    await page.setViewportSize({ width, height: 820 })
    const problems = await page.evaluate(() => {
      const issues = []
      if (document.documentElement.scrollWidth > innerWidth) issues.push('width')
      for (const a of document.links) {
        const local = a.getAttribute('href').startsWith('#')
        const allowed = ['https://coder.lab.apple1ab.site', 'https://cloud.lab.apple1ab.site']
        if (local ? !document.getElementById(a.hash.slice(1)) : !allowed.includes(a.origin)) issues.push('url')
        if (!a.innerText.trim() || a.getBoundingClientRect().height < 12) issues.push('hidden link')
      }
      return issues
    })
    assert.deepEqual(problems, [], name + ' ' + width + ' ' + problems.join(', '))
    for (const link of await page.locator('nav a').all()) {
      await link.click()
      const offset = await page.evaluate(() => {
        const top = document.querySelector(':target').getBoundingClientRect().top
        return top - document.querySelector('nav').getBoundingClientRect().bottom
      })
      assert.ok(offset >= -1 && offset < 80, name + ' hidden section at ' + width + 'px, offset ' + offset)
    }
  }
  await page.emulateMedia({ media: 'print' })
  const margins = await page.locator('article').evaluateAll((sheets) =>
    sheets.map((s) => {
      const footer = s.querySelector('footer').getBoundingClientRect()
      const body = s.querySelector('.body').getBoundingClientRect()
      return Math.round(Math.min(s.getBoundingClientRect().bottom - footer.bottom, footer.top - body.bottom))
    }),
  )
  assert.ok(
    margins.every((v) => v >= 0),
    name + ' print layout ' + margins.join(', '),
  )
  await page.pdf({
    path: path.join(folder, name + '.pdf'),
    printBackground: true,
    preferCSSPageSize: true,
    tagged: true,
    outline: true,
  })
  await page.emulateMedia({ media: 'screen' })
  console.log('PASS', name, pages, 'sheets in print and', widths.length, 'screen widths')
}

async function checkGallery(page) {
  const widths = [320, 375, 390, 460, 461, 740, 760, 761, 768, 940, 941, 1024, 1280, 1360, 1536]
  await page.goto(source('preview'))
  await checkChinese(page)
  assert.equal(await page.locator('figure').count(), Number(count))
  assert.equal(await page.locator('#photo img').count(), Number(count) * 2)
  // Decode the full set once in order, then check natural dimensions on
  // each layout. Decoding every screenshot concurrently strains Chromium.
  await page.evaluate(async () => {
    for (const image of document.querySelectorAll('#photo img')) await image.decode()
  })
  for (const width of widths) {
    await page.setViewportSize({ width, height: width === 941 ? 620 : 850 })
    await page.goto('about:blank')
    await page.goto(source('preview'))
    const first = width > 760 ? '#desktop' : '#mobile'
    await page.waitForSelector(first + '[aria-pressed="true"]')
    const failed = await page.evaluate(() => {
      const byId = (id) => document.getElementById(id)
      const picker = byId('choose')
      const problems = []
      const selectors = [
        '#top',
        'body',
        'nav',
        '.mode',
        '#name',
        '.above',
        '.toolbar',
        '#desc',
        '.frame',
        '.caption',
        '.arrows',
      ]
      for (const option of picker.options) {
        picker.selectedIndex = option.index
        picker.dispatchEvent(new Event('change'))
        for (const mode of ['desktop', 'mobile']) {
          byId(mode).click()
          const visible = document.querySelectorAll('figure:not([hidden]) img:not([hidden])')
          const active = document.querySelector('nav [aria-current]')
          const clipped = selectors.filter((selector) => {
            const el = document.querySelector(selector)
            return el.clientWidth && el.scrollWidth > el.clientWidth + 1
          })
          if (
            clipped.length ||
            document.documentElement.scrollWidth > innerWidth + 1 ||
            visible.length !== 1 ||
            !visible[0].naturalWidth ||
            !visible[0].width ||
            !active ||
            !active.textContent.includes(byId('name').textContent) ||
            (active.clientWidth && active.getBoundingClientRect().bottom > innerHeight + 1)
          )
            problems.push([option.index, mode, clipped])
        }
      }
      return problems.slice(0, 3)
    })
    assert.deepEqual(failed, [], 'width ' + width + ' ' + JSON.stringify(failed))
  }
  await page.locator('#help').click()
  await page.locator('#scope').waitFor()
  await page.keyboard.press('Escape')
  await page.locator('#scope').waitFor({ state: 'hidden' })
  await page.locator('#prev').click()
  await page.locator('#desktop').click()
  await page.locator('#zoom').click()
  await page.locator('#full').waitFor()
  await page.locator('#full .close').click()
  await page.keyboard.press('ArrowRight')
  assert.ok(await page.locator('#next').isDisabled())
  console.log('PASS', widths.length * 2 * count, 'layouts, keyboard and zoom')
}

async function verify() {
  const browser = await launchPreview()
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' })
    page.setDefaultTimeout(6000)
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message.slice(0, 120)))
    page.on('console', (msg) => {
      if (msg.type() === 'error') errors.push(msg.text().slice(0, 120))
    })
    await page.route(/^https?:/, (route) => {
      errors.push('unexpected external request')
      return route.abort()
    })
    for (const [name, pages] of Object.entries(JSON.parse(books))) await checkGuide(page, name, pages)
    await checkGallery(page)
    assert.deepEqual(errors, [])
  } finally {
    await browser.close()
  }
}

verify().catch((e) => {
  console.error(e.stack.slice(0, 950))
  process.exitCode = 1
})
