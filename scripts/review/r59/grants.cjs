// Read only the signed-in person's filter results. Counts, names and states
// change during normal use and must not be pinned to a historic student.
const assert = require('node:assert/strict')

async function checkAdminGrants(page, me) {
  const { subject } = await me.json()
  const owner = subject.coder_user_id
  assert(subject.is_admin && /^[0-9a-f-]{36}$/.test(owner), 'expected an administrator')
  const list = page.locator('section.activity-list')
  const tabs = page.getByRole('group', { name: '按状态筛选授权' })
  const labels = new Map([
    ['ACTIVE', '生效中'], ['IN_USE', '任务使用中'], ['REVOKED', '已撤销'], [null, '全部'],
  ])
  const person = page.getByLabel('按成员筛选')
  for (const [state, text] of labels) {
    const tab = tabs.getByRole('button', { name: text, exact: true })
    const [response] = await Promise.all([
      page.waitForResponse(r => {
        const url = new URL(r.url())
        return url.pathname === '/api/v2/lab/platform/admin/grants' &&
          url.searchParams.get('subject_id') === owner && url.searchParams.get('state') === state
      }),
      state === 'ACTIVE' ? person.selectOption({ value: owner }) : tab.click(),
    ])
    assert.equal(response.status(), 200)
    const { items } = await response.json()
    await list.waitFor()
    assert.equal(await tab.getAttribute('aria-pressed'), 'true')
    const rows = list.locator('article')
    assert.equal(await rows.count(), items.length)
    for (const [index, grant] of items.entries()) {
      assert(grant.subject_id === owner && (!state || grant.state === state), 'unexpected grant scope')
      const row = rows.nth(index)
      assert((await row.locator('.grant-ids').textContent()).includes(grant.id), 'unexpected grant row')
      assert((await row.locator('.grant-owner').getAttribute('href')).endsWith('/admin/users/' + owner))
      if (state) assert.equal(await row.locator('.pill').innerText(), text)
      if (grant.state === 'REVOKED') assert.equal(await row.getByRole('button', { name:'撤销' }).count(), 0)
    }
  }
  console.log('PASS administrator grant scope, results and filters, read only')
}

module.exports = { checkAdminGrants }
