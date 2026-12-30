// Synthetic account only. Verify the controls and the exact writes, including
// writes the administrator did not request (GPU, account status and storage).
const assert = require('node:assert/strict')
const { launchPreview } = require('./launch.cjs')
const { portalPage, fixture } = require('./portal.cjs')
const { credits } = require('./credits.cjs')
const { gpu } = require('./training-profile.cjs')
const catalog = require('../../../../services/lab-policy/internal/model/student_access.json')
const [dist, out] = process.argv.slice(2)

function setup() {
  const me = fixture('me/me-admin')
  const user = fixture('r13-observed-state').admin_users.find((row) => row.subject.username === 'r8-member')
  const owner = user.subject.coder_user_id
  const detail = '/admin/users/' + owner
  const path = '/admin/resource-templates'
  const requestId = crypto.randomUUID()
  Object.assign(user.subject, {
    username: 'lin-xy',
    display_name: '林晓雨',
    academic_role: 'student',
    status: 'active',
    is_admin: false,
  })
  user.home.status = 'READY'
  user.home.quota = { configured: true, hard_limit_bytes: 100 * 2 ** 30, enforce: 'longhorn' }
  user.limits = {
    ...user.limits,
    cpu_millicores: 2000,
    memory_bytes: 8 * 2 ** 30,
    max_workspaces: 1,
    home_bytes: 100 * 2 ** 30,
    gpu_standard: 0,
  }
  Object.assign(user, { monthly_credits: 60, settings_revision: 'initial', gpu_access_managed: true })
  const profiles = [
    { key: 'starter', cores: 2, memory_gib: 8, home_gib: 20, workspaces: 1 },
    { key: 'research', cores: 4, memory_gib: 16, home_gib: 50, workspaces: 2 },
  ]
  const member = {
    request_id: requestId,
    coder_user_id: owner,
    stage: 'linked',
    username: 'lin-xy',
    display_name: '林晓雨',
    role: 'student',
    profile: 'starter',
  }
  const student = {
    id: requestId,
    username: 'lin-xy',
    coder_user_id: owner,
    revision: 2,
    stage: 'ready',
    busy: false,
    storage_busy: false,
    compute: true,
    settings: { gpus: 0, training: 'single', exchange: false, projects: true, advisors: [] },
    observed: { training: true, exchange: false, projects: true, advisors: [] },
  }
  const services = { catalog, advisors_available: true, advisors: [], students: [student] }
  const bill = credits()
  const cost = {
    card_seconds: 5400,
    used_point_seconds: 5400,
    held_point_seconds: 0,
    returned_point_seconds: 16200,
    waived_point_seconds: 0,
  }
  const line = {
    ...cost,
    id: crypto.randomUUID(),
    source: 'training',
    gpu_type_id: gpu,
    cards: 2,
    rate_version: 't4-v1',
    points_per_hour: 1,
    assigned_at: '2026-12-29T16:00:00Z',
    max_seconds: 10800,
    queue_seconds: 0,
    state: 'closed',
    outcome: 'completed',
    review: false,
  }
  Object.assign(bill, cost, { available_point_seconds: 210600, entry_count: 1, items: [line] })
  let template
  const writes = []
  const respond = async (method, key, request) => {
    if (method === 'GET') {
      const json = {
        '/me': me,
        '/me/storage-access': { datasets: false, models: false, exchange_bytes: 0 },
        '/training/capabilities': { enabled: false },
        '/admin/users': { items: [user], next_cursor: null },
        '/admin/members': { enabled: true, profiles, items: [member], services },
        [detail]: user,
        [path]: { items: template ? [template] : [] },
        [detail + '/gpu-credits']: bill,
      }[key]
      if (json) return { json }
      return
    }
    const body = request.postDataJSON()
    assert.equal(request.headers()['x-lab-csrf'], me.csrf_token)
    assert(request.headers()['idempotency-key'])
    if (method === 'PUT' && key.startsWith(path + '/')) {
      const id = key.split('/').at(-1)
      assert.equal(body.expected_revision, template?.revision ?? 0)
      if (template) assert.equal(id, template.id)
      template = { ...body.spec, id, revision: body.expected_revision + 1 }
      writes.push('save')
      return { json: template }
    }
    if (method === 'POST' && key === path + '/' + template.id + '/archive') {
      assert.deepEqual(body, { expected_revision: 2 })
      template = undefined
      writes.push('archive')
      return { json: { archived: true } }
    }
    if (method === 'PATCH' && key === detail + '/settings') {
      assert.deepEqual(body, {
        expected_revision: 'initial',
        template: { id: template.id, revision: 2, apply_gpu: false },
        reason: '课题开通',
      })
      writes.push('assign')
      user.settings_revision = 'confirmed'
      user.limits.cpu_millicores = template.cores * 1000
      user.limits.memory_bytes = template.memory_gib * 2 ** 30
      user.limits.max_workspaces = template.workspaces
      return { json: user }
    }
  }
  return { respond, writes }
}

async function run(browser, width, scheme) {
  const { respond, writes } = setup()
  const { page, open, capture, close } = await portalPage(browser, { dist, out, width, scheme, respond })
  const modal = page.getByRole('dialog')
  const click = (name, scope = page) => scope.getByRole('button', { name, exact: true }).click()
  const inspect = async (name) => {
    assert(
      await modal.evaluate((el) =>
        [el, ...el.querySelectorAll('.modal-body,.modal-footer,.field,table')].every(
          (n) => n.scrollWidth <= n.clientWidth + 1,
        ),
      ),
    )
    await capture(name)
  }
  try {
    await open('/admin/users')
    await click('资源模板')
    await click('新建模板')
    await modal.getByLabel('模板名称').fill('视觉组 · 双卡训练')
    await modal.getByLabel('CPU 核数').fill('8')
    await modal.getByLabel('GPU 权限').selectOption('2')
    await inspect('template-new')
    await click('保存模板')
    await click('编辑 视觉组 · 双卡训练')
    await modal.getByLabel('内存（GiB）').fill('32')
    await click('保存模板')
    await modal.getByText(/已保存/).waitFor()
    await inspect('template-list')
    await click('关闭', modal)
    await click('新建账号')
    await modal.getByLabel('资源模板', { exact: true }).selectOption({ label: '视觉组 · 双卡训练' })
    assert.equal(await modal.getByLabel('GPU 权限').inputValue(), '2')
    await inspect('template-member')
    await click('取消', modal)
    await page.locator('.member-row').click()
    await click('套用模板')
    await modal.getByLabel('资源模板').selectOption({ label: '视觉组 · 双卡训练' })
    const toggle = modal.getByRole('checkbox', { name: /同时更新/ })
    assert(!(await toggle.isChecked()))
    await modal.getByText(/保留原容量/).waitFor()
    await modal.getByLabel(/变更原因/).fill('课题开通')
    await inspect('template-apply')
    await click('确认套用')
    await page.getByText('已保存', { exact: true }).waitFor()
    await click('用量明细')
    await modal.getByText(/独立训练 · Tesla T4/).click()
    await modal.getByText('运行 45 分钟').waitFor()
    await inspect('template-bill')
    await click('完成', modal)
    await open('/admin/users')
    await click('资源模板')
    await click('停用 视觉组 · 双卡训练')
    await click('确认停用')
    await modal.getByText(/已停用/).waitFor()
    assert.deepEqual(writes, ['save', 'save', 'assign', 'archive'])
    console.log('PASS resource template lifecycle, GPU opt-in and monthly statement', width, scheme)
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
