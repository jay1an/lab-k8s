/** Exercise name recovery without changing any credentials or live users. */
const assert = require('node:assert/strict')

function nameChanges(items, subject) {
  const attempts = []
  async function handle(key, body, route) {
    const row = items.find(item => key === '/admin/members/' + item.request_id + '/display-name')
    assert(row)
    assert.deepEqual(body, { username: row.username, display_name: body.display_name, name_revision: 1 })
    attempts.push(body.display_name)
    if (body.display_name === '同学') {
      return route.fulfill({ status: 400, json: { code: 'INVALID_ARGUMENT', details: { reason: 'display_name' } } })
    }
    if (body.display_name === '何安') {
      return route.fulfill({ status: 409, json: { code: 'CONFLICT', details: { reason: 'name_changed' } } })
    }
    if (row.stage === 'waiting' && !row.pending_display_name) {
      row.pending_display_name = body.display_name
      return route.abort()
    }
    if (row.pending_display_name) assert.equal(body.display_name, row.pending_display_name)
    delete row.pending_display_name
    if (subject.username === row.username) subject.display_name = body.display_name
    const result = { display_name: body.display_name, name_revision: 2 }
    Object.assign(row, result)
    return route.fulfill({ json: result })
  }

  async function verify({ click, page, modal, screenshot }) {
    const input = modal.getByLabel('姓名', { exact: true })
    await click('补录姓名 · teacher-24')
    assert(await input.evaluate(node => node === document.activeElement))
    assert(await modal.getByRole('button', { name: '保存姓名' }).isDisabled())
    await input.fill('胡'.repeat(65))
    await click('保存姓名', modal)
    await modal.getByText(/最多 64/).waitFor()
    assert.deepEqual(attempts, [])
    await input.fill('顾清')
    await screenshot('name')
    await click('保存姓名', modal)
    await modal.getByText(/暂时无法确认/).waitFor()
    assert(await input.evaluate(node => node.readOnly))
    await click('取消', modal)
    await click('继续更新姓名 · teacher-24')
    assert.equal(await input.inputValue(), '顾清')
    assert(await input.evaluate(node => node.readOnly))
    await click('继续更新', modal)
    await page.getByText('顾清', { exact: true }).waitFor()
    await page.getByText('林晓雨', { exact: true }).click()
    await click('修改姓名 · lin-xy')
    await input.fill('何安')
    await click('保存姓名', modal)
    await modal.getByText(/姓名已由其他管理员/).waitFor()
    await click('关闭并刷新', modal)
    await click('修改姓名 · lin-xy')
    assert.equal(await input.inputValue(), '林晓雨')
    await input.fill('同学')
    await click('保存姓名', modal)
    await modal.getByText(/不能只填账号/).waitFor()
    await input.fill('林筱雨')
    await click('保存姓名', modal)
    await page.getByRole('heading', { name: '林筱雨' }).waitFor()
    await screenshot('corrected')
    assert.deepEqual(attempts, ['顾清', '顾清', '何安', '同学', '林筱雨'])
    assert(!await page.evaluate(() => /林筱雨|顾清/.test(JSON.stringify([localStorage, sessionStorage]))))
    console.log('PASS name entry, interrupted retry, edit conflict and linked profile')
  }

  return { handle, verify }
}

module.exports = { nameChanges }
