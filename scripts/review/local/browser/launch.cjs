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
  if (fs.existsSync(path.join(fonts, 'fonts.conf'))) env.FONTCONFIG_PATH = fonts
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

module.exports = { launchPreview, browserTools }
