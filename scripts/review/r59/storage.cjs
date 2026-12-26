const assert = require('node:assert/strict')

async function measurement(page, response) {
  const disk = (await response.json()).home.disk_usage
  const metrics = page.locator('.disk-main .disk-space')
  const usage = page.getByRole('meter', { name: '个人盘使用量', exact: true })
  if (disk?.status === 'fresh') {
    await usage.waitFor()
    assert.equal(Number(await usage.getAttribute('value')), disk.used_bytes)
    assert.equal(Number(await usage.getAttribute('max')), disk.total_bytes)
    assert.match(await metrics.innerText(), /可用/)
  } else {
    if (disk?.status === 'stale') assert.match(await metrics.innerText(), /上次已用[\s\S]+测量于/)
    else assert.equal(await metrics.innerText(), '暂无用量记录')
    assert.doesNotMatch(await metrics.innerText(), /可用|未知/)
    assert.equal(await usage.count(), 0)
  }
  console.log('PASS disk measurement', disk?.status || 'absent')
}

// The browser harness allows only read requests to the lab API.
// Exercise the same lazy history that a student gets, without changing the schedule.
async function backup(page, host) {
  const card = page.locator('main .disk-backup')
  await card.getByRole('button', { name: '立即备份' }).waitFor()
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === host + '/api/v2/lab/platform/me/home/backups' && r.ok()),
    card.getByText('备份记录', { exact: true }).click(),
  ])
  const { items } = await response.json()
  const done = items.filter((item) => item.trigger !== 'scheduled' && ['READY', 'FAILED'].includes(item.status))
  if (done.length) {
    const list = card.getByRole('list', { name: '手动备份记录' })
    await list.waitFor()
    assert.equal(await list.getByRole('listitem').count(), Math.min(5, done.length))
  } else {
    await card.getByText(/暂无手动备份记录|上次手动备份成功/).waitFor()
  }
  await card.getByText('额外备份设置', { exact: true }).click()
  await card.getByLabel('备份频率').waitFor()
  assert.equal(await card.getByRole('button', { name: '保存备份设置' }).isDisabled(), true)
  assert.doesNotMatch(await card.innerText(), /[a-f0-9]{8}-[a-f0-9]{4}-|无法读取/)
  console.log('PASS backup receipt, history rows', Math.min(5, done.length), 'unchanged schedule')
}

module.exports = { measurement, backup }
