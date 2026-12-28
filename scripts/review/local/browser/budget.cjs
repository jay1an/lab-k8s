// Exercise the student dashboard with a temporary grant only usable on restart.
const assert = require('node:assert/strict')

async function budget({ data, page, open, capture }) {
  const { me } = data
  const original = structuredClone(me)
  const now = Date.now()
  const grant = {
    id: crypto.randomUUID(), subject_id: me.subject.coder_user_id, workspace_id: crypto.randomUUID(),
    state: 'ACTIVE', uses_consumed: 0,
    valid_from: new Date(now - 60000).toISOString(), valid_until: new Date(now + 3600000).toISOString(),
    spec: { pool: 'gpu-standard', gpu_scope: 'tier_extra', max_uses: 1, max_concurrent: 1,
      max_spec: { gpu_standard: 1, gpu_premium: 0, cpu_millicores: 0, memory_bytes: 0 } },
  }
  me.grants = [grant]
  const view = me.usage
  view.usage.cpu_millicores = 1500
  view.reserved.cpu_millicores = 500
  view.effective.cpu_millicores = view.limits.cpu_millicores - 2000
  await open('/')
  const panel = page.getByRole('region', { name: '额度', exact: true })
  await panel.getByText('仅限原工作区').waitFor()
  await panel.getByRole('img', { name: /CPU，已用 1.5 核，预留 0.5 核，剩余 6 核/ }).waitFor()
  await capture('workspace-bound')
  if (page.viewportSize().width <= 960) {
    const cpu = await panel.getByRole('img', { name: /^CPU，/ }).boundingBox()
    const memory = await panel.getByRole('img', { name: /^内存，/ }).boundingBox()
    assert.ok(cpu && memory && cpu.x < memory.x)
    const gap = Math.abs(cpu.y - memory.y)
    console.log('CPU and memory meter offset', page.viewportSize().width, gap)
    assert.ok(gap <= 1, 'meter rows need to align when only one has a reservation')
  }

  // Revoking a future grant must immediately restore the application option.
  delete grant.workspace_id
  grant.valid_from = new Date(now + 60000).toISOString()
  grant.state = 'REVOKED'
  grant.revoked_at = new Date(now).toISOString()
  view.usage_source = 'mixed'
  view.reserved.memory_bytes = null
  await open('/')
  await panel.getByText('需申请', { exact: true }).waitFor()
  await panel.getByText('部分用量仍在更新').waitFor()
  assert.equal(await panel.getByRole('img', { name: /^内存/ }).count(), 0)
  assert.doesNotMatch(await panel.innerText(), /已授权|待生效/)
  await capture('workspace-revoked')
  Object.assign(me, original)
}

module.exports = { budget }
