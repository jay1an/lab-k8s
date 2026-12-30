// The portal receives only synthetic replies. Any unexpected read or write fails the test.
const assert = require('node:assert/strict')
const { launchPreview } = require('./launch.cjs')
const { portalPage, fixture } = require('./portal.cjs')
const { credits } = require('./credits.cjs')
const { gpuHistory, historyControls } = require('./gpu-history.cjs')
const [dist, out] = process.argv.slice(2)

function member(username, display_name, training, development, options = {}) {
  const card_seconds = (training + development) * 3600
  const row = {
    coder_user_id: crypto.randomUUID(),
    username,
    display_name,
    status: 'active',
    academic_role: 'student',
    is_admin: false,
    verification: false,
    monthly_credits: 60,
    extra_credits: 0,
    used_point_seconds: card_seconds,
    held_point_seconds: 0,
    waived_point_seconds: 0,
    returned_point_seconds: 0,
    card_seconds,
    entry_count: Number(training > 0) + Number(development > 0),
    training_count: Number(training > 0),
    training_card_seconds: training * 3600,
    open_count: 0,
    review_count: 0,
    ...options,
  }
  row.available_point_seconds =
    (row.monthly_credits + row.extra_credits) * 3600 - row.used_point_seconds - row.held_point_seconds
  return row
}

function activity(rows) {
  const at = (offset) => new Date(Date.now() + offset * 1000).toISOString()
  const card = (index, owner, source, utilization_percent, memory) => ({
    index,
    model: 'Tesla T4',
    utilization_percent,
    memory_used_bytes: memory * 2 ** 30,
    memory_total_bytes: 15 * 2 ** 30,
    allocation: owner ? 'allocated' : 'unallocated',
    occupant: owner && { username: owner.username, display_name: owner.display_name, source },
  })
  const node = (name, allocated, devices) => ({
    name,
    state: 'ready',
    allocatable: 2,
    allocated,
    sample_at: at(-4),
    sample_until: at(55),
    allocations_until: at(55),
    assignment_until: at(55),
    complete: true,
    devices,
  })
  return {
    as_of: at(0),
    cluster: {
      fresh_until: at(60),
      nodes: [
        node('lab-t4-01', 2, [card(0, rows[0], 'training', 98, 12.25), card(1, rows[0], 'training', 92, 12)]),
        node('lab-t4-02', 1, [card(0, rows[1], 'workspace', 6, 2.5), card(1, undefined, '', 0, 0)]),
      ],
    },
    queue: [
      {
        username: rows[2].username,
        display_name: rows[2].display_name,
        cards: 2,
        queued_at: at(-195),
        reason: 'waiting_for_node',
      },
    ],
  }
}

function setup() {
  const me = fixture('me/me-admin')
  const rows = [
    member('lin-xy', '林晓雨', 28.5, 4.25, { open_count: 1, held_point_seconds: 3600 }),
    member('chen-y', '陈宇', 8, 2.75, { open_count: 1, monthly_credits: 12, held_point_seconds: 7200 }),
    member('zhou-an', '周安', 64.25, 1.5, { extra_credits: 4 }),
    member('song-q', '宋晴', 0, 0),
    member('teacher-demo', '杨老师', 0, 2.5, { academic_role: 'teacher', is_admin: true }),
    member('trial', '', 0, 15 / 3600, { verification: true, review_count: 1 }),
  ]
  const readings = []
  let startup = false
  async function respond(method, key, request, params) {
    assert.equal(method, 'GET')
    const period = params.get('period') || '2026-12'
    if (key === '/admin/gpu-history') return { json: gpuHistory(params, startup) }
    const json = {
      '/me': me,
      '/me/storage-access': { datasets: false, models: false, exchange_bytes: 0 },
      '/training/capabilities': { enabled: false },
      '/admin/gpu-activity': activity(rows),
      '/admin/gpu-credits': {
        period,
        simulated: true,
        current_period: '2026-12',
        as_of: new Date().toISOString(),
        tracking_since: '2026-11-12T00:00:00Z',
        items: rows,
        pending_students: [{ username: 'pending', display_name: '王一' }],
      },
    }[key]
    if (json) return { json }
    if (key === '/admin/users/' + rows[0].coder_user_id + '/gpu-credits') {
      readings.push(params.get('period'))
      const items = ['training', 'workspace'].map((source, index) => {
        const seconds = index ? 15300 : 102600
        return {
          id: crypto.randomUUID(),
          source,
          cards: index ? 1 : 2,
          points_per_hour: 1,
          rate_version: 't4-v1',
          gpu_type_id: 'tesla-t4-16gb',
          max_seconds: 54000,
          queue_seconds: 0,
          assigned_at: period + '-21T06:00:00Z',
          state: index ? 'closed' : 'running',
          review: false,
          card_seconds: seconds,
          used_point_seconds: seconds,
          held_point_seconds: index ? 0 : 3600,
          waived_point_seconds: 0,
          returned_point_seconds: 0,
        }
      })
      return { json: { ...credits(), ...rows[0], period, items } }
    }
  }
  return {
    respond,
    readings,
    resetHistory: () => {
      startup = true
    },
  }
}

async function run(browser, width, scheme) {
  const { respond, readings, resetHistory } = setup()
  const { page, open, capture, close } = await portalPage(browser, { dist, out, width, scheme, respond })
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const list = page.getByRole('list', { name: '账号积分' })
  const count = async (n) => assert.equal(await list.getByRole('listitem').count(), n)
  const check = async () => {
    const overflow = await page
      .locator(
        '.gpu-dashboard section, .gpu-dashboard li, .gpu-dashboard select, .gpu-dashboard button, .modal-body',
      )
      .evaluateAll((nodes) =>
        nodes
          .filter((n) => n.clientWidth > 0 && n.scrollWidth > n.clientWidth + 2)
          .map((n) => n.className || n.tagName),
      )
    assert.deepEqual(overflow, [])
    // A second line (extra credits, negative balance, open runs) must
    // never vertically displace the main figures in the neighbouring cells.
    assert.ok(
      await list.locator('.gpu-person').evaluateAll((items) =>
        items.every((item) => {
          const tops = [...item.children].slice(1, 4).map((cell) => cell.getBoundingClientRect().top)
          return Math.max(...tops) - Math.min(...tops) < 1
        }),
      ),
    )
  }
  try {
    await open('/admin/gpu')
    await list.getByText('林晓雨').waitFor()
    await page.getByRole('region', { name: 'lab-t4-01' }).waitFor()
    await count(6)
    await page.getByText('查看排队的 1 项训练').click()
    await page.getByText(/已等/).waitFor()
    await capture('gpu-overview')
    await check()
    await list.getByText('验收', { exact: true }).waitFor()
    await click('仅学生')
    await page.getByLabel('排除验收账号').check()
    await count(4)
    await page.getByLabel('按用量筛选').selectOption('over')
    await count(1)
    await list.getByText('周安').waitFor()
    await page.getByLabel('按用量筛选').selectOption('all')
    await page.getByLabel('搜索姓名或账号').fill('LIN-XY')
    await count(1)
    await click('上月')
    await page.getByText('2026 年 11 月', { exact: true }).waitFor()
    await click('查看 lin-xy 的积分明细')
    const modal = page.getByRole('dialog')
    await modal.getByText(/已用 32.75 分/).waitFor()
    assert.deepEqual(readings, ['2026-11'])
    assert.equal(await modal.getByText('本月追加').count(), 0)
    await check()
    await click('完成')
    await click('回到本月')
    await page.getByText('2026 年 12 月', { exact: true }).waitFor()
    await count(1)
    await historyControls(page, capture, check, resetHistory)
    console.log('PASS GPU activity, account scopes, trend selection and low-use evidence', width, scheme)
  } finally {
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    for (const [width, scheme] of [
      [1360, 'light'],
      [390, 'dark'],
      [320, 'light'],
      [1024, 'dark'],
    ])
      await run(browser, width, scheme)
  } finally {
    await browser.close()
  }
}
main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
