// Exercise the manual action through the production HTTP client, including
// the gap between acceptance and a confirmed snapshot. Only synthetic writes.
const assert = require('node:assert/strict')
const { portalPage } = require('./portal.cjs')

async function storage(browser, options, data) {
  const owner_id = data.me.subject.coder_user_id
  const before = new Date(Date.now() - 3600000).toISOString()
  const accepted = {
    owner_id,
    backup_id: crypto.randomUUID(),
    status: 'PENDING',
    trigger: 'manual',
    created_at: new Date().toISOString(),
  }
  const settings = {
    owner_id,
    enabled: false,
    frequency: 'manual',
    active: null,
    latest: null,
    target_configured: true,
    target_state: 'READY',
    last_confirmed_success_at: before,
    scheduled: { platform_daily: true, state: 'success', observed_at: before, last_success_at: before },
  }
  let posts = 0,
    history = 0
  const delayed = Promise.withResolvers()
  async function respond(method, path, request) {
    if (path === '/me/home/backup-settings') {
      if (method === 'PUT') {
        assert.deepEqual(request.postDataJSON(), { enabled: true, frequency: 'weekly' })
        Object.assign(settings, request.postDataJSON())
      } else if (method !== 'GET') return
      if (settings.active) await delayed.promise
      return { json: settings }
    }
    if (path !== '/me/home/backups') return data.respond(method, path)
    if (method === 'POST') {
      posts++
      settings.active = settings.latest = accepted
      return { status: 202, json: accepted }
    }
    if (method !== 'GET') return
    history++
    return {
      json: {
        active: null,
        latest: settings.latest,
        items: [
          settings.latest,
          {
            ...accepted,
            backup_id: crypto.randomUUID(),
            created_at: before,
            status: 'FAILED',
            error_message: 'private detail',
          },
        ],
      },
    }
  }
  const { page, open, capture, close } = await portalPage(browser, { ...options, respond })
  try {
    await open('/storage')
    const card = page.locator('.disk-backup')
    const now = card.getByRole('button', { name: '立即备份' })
    await now.waitFor()
    assert.equal(history, 0)
    const original = await card.locator('.disk-last strong').innerText()
    await now.click()
    await card.getByText(/排队中/).waitFor()
    assert.equal(await now.isEnabled(), false)
    assert.equal(await card.locator('.disk-last strong').innerText(), original)
    await capture('disk-accepted')
    const completed_at = new Date().toISOString()
    Object.assign(settings, {
      active: null,
      last_confirmed_success_at: completed_at,
      last_success_at: completed_at,
      latest: { ...accepted, status: 'READY', source_snapshot_at: accepted.created_at, completed_at },
    })
    delayed.resolve()
    await card.getByText('手动备份已完成').waitFor()
    assert.notEqual(await card.locator('.disk-last strong').innerText(), original)
    assert.equal(history, 0)
    await card.getByText('备份记录', { exact: true }).click()
    await card.getByRole('list', { name: '手动备份记录' }).waitFor()
    assert.equal(history, 1)
    assert.equal(posts, 1)
    assert.doesNotMatch(await card.innerText(), /private detail|[a-f0-9]{8}-[a-f0-9]{4}-/)
    await card.getByText('额外备份设置').click()
    await card.getByLabel('备份频率').selectOption('weekly')
    await card.getByRole('button', { name: '保存备份设置' }).click()
    await card.getByText('备份设置已保存。').waitFor()
    assert.equal(await card.getByLabel('备份频率').inputValue(), 'weekly')
    await capture('disk-records')
  } finally {
    delayed.resolve()
    await close()
  }
}

module.exports = { storage }
