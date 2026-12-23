// Test and acceptance scripts use the same locked Chromium dependencies.
const fs = require('node:fs')
const path = require('node:path')
const { createRequire } = require('node:module')

function browserTools() {
  const directory = process.env.LAB_BROWSER_DEPS || __dirname
  const deps = createRequire(path.resolve(directory, 'package.json'))
  for (const name of ['playwright-core', '@sparticuz/chromium']) {
    try {
      deps.resolve(name)
    } catch {
      throw new Error('Run npm ci --prefix scripts/review/local/browser --ignore-scripts first')
    }
  }
  return { chromium: deps('playwright-core').chromium, chrome: deps('@sparticuz/chromium') }
}

// Only for local previews. Prevent a fixture from following an external login link.
async function launchPreview({ loopback = false } = {}) {
  const { chromium, chrome } = browserTools()
  const fonts = path.resolve(__dirname, '../../../../target/review-fonts')
  const env = { ...process.env }
  if (!env.FONTCONFIG_FILE && fs.existsSync(path.join(fonts, 'fonts.conf'))) env.FONTCONFIG_PATH = fonts
  const exclude = loopback ? ',EXCLUDE 127.0.0.1' : ''
  return chromium.launch({
    executablePath: await chrome.executablePath(),
    env,
    args: [
      '--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND' + exclude,
      ...chrome.args.filter(a => !/single-process|insecure|disable-web-security|ignore-certificate/.test(a)),
    ],
  })
}

async function checkChinese(page) {
  // DOM text and widths can look valid even if all Chinese characters become squares.
  const distinct = await page.evaluate(async () => {
    await document.fonts.ready
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 48
    const ctx = canvas.getContext('2d')
    ctx.font = '32px sans-serif'
    function glyph(text) {
      ctx.clearRect(0, 0, 48, 48)
      ctx.fillText(text, 1, 36)
      return canvas.toDataURL()
    }
    return new Set(['论', '文', '网', '盘'].map(glyph)).size === 4
  })
  if (distinct) return
  const message = 'Missing Chinese glyphs. Set LAB_TEST_CJK_FONT to a local CJK font or supply LAB_TEST_NEXTCLOUD.'
  if (process.env.LAB_BROWSER_CJK) throw new Error(message)
  console.warn(message)
}

module.exports = { launchPreview, browserTools, checkChinese }
