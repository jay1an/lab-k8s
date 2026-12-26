// Log in through Nextcloud's real form and return to the app under test.
// The disposable PHP server handles one request at a time. Do not load an
// unrelated default dashboard and its assets between login and the app.
const assert = require('node:assert/strict')

const target = '/index.php/apps/lab_papers/'
const navigation = { waitUntil: 'domcontentloaded', timeout: 30000 }

async function openPapers(page, base, user, password) {
  assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/)
  const login = new URL('/login', base)
  login.searchParams.set('redirect_url', target)
  const events = []
  function observe(response) {
    const request = response.request()
    if (!request.isNavigationRequest() || request.frame() !== page.mainFrame()) return
    const url = new URL(response.url())
    const step = url.pathname.endsWith('/login') ? 'form' : url.pathname === target ? 'papers' : 'other'
    events.push([request.method(), step, response.status()])
  }
  page.on('response', observe)
  try {
    await page.goto(login.href, navigation)
    const url = new URL(page.url())
    assert.ok(url.origin === base && url.pathname.endsWith('/login'), 'expected the local login form')
    await page.locator('input[name=user]').fill(user)
    await page.locator('input[name=password]').fill(password)
    // Await the specific document, not the click's implicit load event.
    await Promise.all([
      page.waitForURL(url => url.origin === base && url.pathname === target, navigation),
      page.locator('button[type=submit]').click({ noWaitAfter: true }),
    ])
    assert.equal(events.filter(([method, step]) => method === 'POST' && step === 'form').length, 1)
    assert.deepEqual(events.at(-1), ['GET', 'papers', 200])
  } catch (error) {
    // No credentials, query strings, cookies, page text or redirect targets.
    console.error('Local paper login documents', JSON.stringify(events))
    throw error
  } finally {
    page.off('response', observe)
  }
}

module.exports = { openPapers }
