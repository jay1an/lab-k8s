// One audited, narrowly bounded approval for the verified QA request.
// A UI mismatch blocks the write, including a different owner, count or time.
const assert = require('node:assert/strict')

module.exports = async function approve(browser, {cookies, owner, body, key, request, cards}) {
  const origin = 'https://coder.lab.apple1ab.site'
  const api = origin + '/api/v2/lab/platform'
  const target = api + '/admin/requests/' + request + '/approve'
  const ctx = await browser.newContext({
    locale: 'zh-CN', timezoneId: 'Asia/Shanghai', serviceWorkers: 'block',
    viewport: { width: 1360, height: 920 }, reducedMotion: 'reduce',
  })
  assert.equal(cards, 4)
  assert.equal(body.run_seconds, 300)
  assert.equal(body.gpu_count, cards)
  assert.equal(Date.parse(body.valid_until) - Date.parse(body.valid_from), 900000)
  const expected = { ...body, valid_from: new Date(body.valid_from).toISOString(),
    valid_until: new Date(body.valid_until).toISOString() }
  const local = time => new Date(Date.parse(time) + 28800000).toISOString().slice(0, 19)
  const page = await ctx.newPage()
  let allow = false, sent = false, blocked = false
  await ctx.addCookies(cookies)
  await ctx.route('**/*', route => {
    const req = route.request(), url = new URL(req.url())
    if (url.origin !== origin) return route.abort()
    if (['HEAD', 'GET'].includes(req.method()) ||
        (req.method() === 'POST' && url.pathname === '/api/v2/authcheck')) return route.continue()
    try {
      assert(allow && !blocked && !sent && req.method() === 'POST' && req.url() === target)
      assert.deepEqual(req.postDataJSON(), expected)
      const headers = req.headers()
      assert(headers['x-lab-csrf'] && headers['idempotency-key'])
      sent = true
      return route.continue({headers: {...headers, 'idempotency-key': key}})
    } catch {
      blocked = true
      return route.abort()
    }
  })
  page.setDefaultTimeout(12000)
  const [who] = await Promise.all([
    page.waitForResponse(r => r.url() === api + '/me' && r.ok()),
    page.goto(origin + '/lab/admin/approvals', {waitUntil: 'domcontentloaded'}),
  ])
  const me = await who.json()
  assert(me.subject.is_admin && me.subject.username === 'r8-admin' && me.subject.coder_user_id !== owner)
  const row = page.locator('article.decision-row').filter({hasText: body.reason})
  await row.getByRole('button', {name:'审批', exact:true}).click()
  const dialog = page.getByRole('dialog')
  const count = dialog.getByRole('combobox', {name:/批准 GPU 卡数/})
  await count.waitFor()
  assert.deepEqual(await count.locator('option').evaluateAll(xs => xs.map(x => x.value)), ['1','2','4'])
  await count.selectOption('2')
  await count.selectOption('4')
  assert.equal(await dialog.getByLabel(/单次运行上限/).inputValue(), '5')
  await dialog.getByRole('button', {name:'自定义时段'}).click()
  const dates = dialog.locator('input[type="datetime-local"]')
  await dates.nth(0).fill(local(body.valid_from))
  await dates.nth(1).fill(local(body.valid_until))
  await dialog.getByLabel(/决定说明/).fill(body.reason)
  allow = true
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === 'POST' && r.url() === target),
    dialog.getByRole('button', {name:'批准并签发授权'}).click(),
  ])
  assert(!blocked && sent && response.ok())
  const result = await response.json()
  assert(result.request.id === request && result.grant.subject_id === owner)
  return result.grant.id
}
