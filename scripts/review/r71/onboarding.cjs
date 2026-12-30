/**
 * Walk through the actual built portal with two synthetic identities.
 * No network pass-through, cookies, real people or persistent volumes.
 * Run from repository root with: node .../onboarding.cjs <dist> <screens>
 */
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { launchPreview } = require('../local/browser/launch.cjs')

const [preview, folder] = process.argv.slice(2)
assert(fs.existsSync(path.join(preview, 'index.html')))
fs.mkdirSync(folder, { recursive: true, mode: 0o700 })
const origin = 'https://coder.lab.apple1ab.site'
const platform = '/api/v2/lab/platform'
const fixture = name => JSON.parse(fs.readFileSync('web/lab-portal/src/fixtures/' + name + '.json'))
const options = [
  { key: 'starter', cores: 2, memory_gib: 8, home_gib: 20, workspaces: 1 },
  { key: 'research', cores: 4, memory_gib: 16, home_gib: 50, workspaces: 2 },
]

function state() {
  const student = fixture('me/me-onboarding')
  const admin = fixture('me/me-admin')
  const member = fixture('r13-observed-state').admin_users.find(u => u.subject.username === 'r8-member')
  member.subject = { ...student.subject, coder_user_id: member.subject.coder_user_id,
    username: 'lin-xiaoyu', display_name: '林晓雨' }
  student.subject = member.subject
  student.home.coder_user_id = member.subject.coder_user_id
  member.home = student.home
  return { student, admin, member, stage: 'available', commands: 0, errors: [] }
}

async function pageFor(browser, test, admin, width, scheme) {
  const ctx = await browser.newContext({
    locale: 'zh-CN', timezoneId: 'Asia/Shanghai', serviceWorkers: 'block',
    reducedMotion: 'reduce', colorScheme: scheme, viewport: { width, height: width < 600 ? 844 : 928 },
  })
  const memberPath = '/admin/users/' + test.member.subject.coder_user_id
  const page = await ctx.newPage()
  page.setDefaultTimeout(5000)
  page.on('pageerror', e => test.errors.push(e.message))
  await ctx.route('**/*', async route => {
    const req = route.request()
    const url = new URL(req.url())
    const file = url.pathname
    if (url.origin !== origin) return route.abort()
    if (req.method() === 'GET') {
      if (req.resourceType() === 'document' && file.startsWith('/lab/')) {
        return route.fulfill({ path: path.join(preview, 'index.html') })
      }
      if (/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(file)) {
        return route.fulfill({ path: path.join(preview, file.slice(5)) })
      }
      const values = {
        '/me': admin ? test.admin : test.student,
        '/me/gpu-credits': require('../local/browser/credits.cjs').credits(),
        [memberPath+'/gpu-credits']: require('../local/browser/credits.cjs').credits(),
        '/admin/resource-templates': {items:[]},
        '/me/storage-access': { datasets: false, models: false, exchange_bytes: 0 },
        '/training/capabilities': { enabled: false },
        ...(admin ? { [memberPath]: { ...test.member, settings_revision: 'onboarding-' + test.stage },
          '/admin/members': { enabled: false, items: [], profiles: [] },
          [memberPath + '/onboarding']: test.stage === 'available'
            ? { stage: 'available', options } : { stage: test.stage, profile: 'research' } } : {}),
      }
      const key = file.slice(platform.length)
      if (file.startsWith(platform) && Object.hasOwn(values, key)) return route.fulfill({ json: values[key] })
    }
    if (admin && file === platform + memberPath + '/onboarding' && req.method() === 'POST') {
      assert.deepEqual(req.postDataJSON(), { username: test.student.subject.username, profile: 'research' })
      assert.equal(req.headers()['x-lab-csrf'], test.admin.csrf_token)
      assert.match(req.headers()['idempotency-key'], /^[a-f0-9-]{36}$/)
      test.commands++
      test.stage = 'namespace'
      test.member.home.status = 'PROVISIONING'
      return route.fulfill({ status: 202, json: { stage: test.stage, profile: 'research' } })
    }
    test.errors.push(req.method() + ' ' + file)
    return route.abort()
  })
  await page.goto(origin + '/lab' + (admin ? memberPath : '/'))
  return page
}

async function inspect(page, key) {
  const { width } = page.viewportSize()
  await page.evaluate(() => document.fonts.ready)
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  assert(overflow <= 1, key + ' overflow ' + overflow)
  await page.screenshot({ path: path.join(folder, key + '-' + width + '.png'), fullPage: true })
}

async function verify(browser, width, scheme) {
  const test = state()
  test.student.subject.academic_role = 'student'
  const page = await pageFor(browser, test, false, width, scheme)
  const heading = (p, name) => p.getByRole('heading', { name, exact: true }).waitFor()
  const button = (p, name) => p.getByRole('button', { name, exact: true })
  try {
    await heading(page, '等待管理员开通开发环境')
    assert.equal(await page.getByRole('link', { name: '新建工作区' }).count(), 0)
    await button(page, '复制账号').waitFor()
    assert.equal(await page.getByRole('link', { name: '我的论文' }).count(), 1)
    await inspect(page, 'student-' + scheme)
    const teacher = state()
    teacher.student.subject.academic_role = 'teacher'
    const office = await pageFor(browser, teacher, false, width, scheme)
    try {
      await heading(office, '导师工作台')
      assert.equal(await office.getByText('等待管理员开通开发环境').count(), 0)
      for (const [name, view] of [['待我审核', 'review'], ['我的学生', 'students']]) {
        const link = office.locator('.teacher-desk').getByRole('link', { name })
        const url = new URL(await link.getAttribute('href'))
        assert.equal(url.origin, 'https://cloud.lab.apple1ab.site')
        assert.equal(url.searchParams.get('redirectUrl'), '/apps/lab_papers/?view=' + view)
      }
      await inspect(office, 'teacher-' + scheme)
      await office.goto(origin + '/lab/guide')
      const guide = office.getByRole('main')
      await guide.getByRole('link', { name: '待我审核' }).waitFor()
      assert.equal(await guide.getByRole('link', { name: '我的学生' }).count(), 1)
      assert.equal(await guide.getByRole('link', { name: '我的论文' }).count(), 0)
      assert.equal(await guide.locator('a[href*="workspaces"]').count(), 0)
      assert.doesNotMatch(await guide.innerText(), /工作区|安装依赖|提交论文材料/)
      await inspect(office, 'teacher-guide-' + scheme)
      assert.deepEqual(teacher.errors, [])
    } finally {
      await office.context().close()
    }
    const panel = await pageFor(browser, test, true, width, scheme)
    try {
      await button(panel, '开通开发环境').waitFor()
      await panel.getByRole('radio', { name: /日常科研/ }).check()
      await inspect(panel, 'admin-' + scheme)
      await button(panel, '开通开发环境').click()
      const dialog = panel.getByRole('dialog')
      await dialog.waitFor()
      assert.match(await dialog.innerText(), /@lin-xiaoyu/)
      await inspect(panel, 'confirm-' + scheme)
      await panel.keyboard.press('Escape')
      await dialog.waitFor({ state: 'hidden' })
      assert.equal(test.commands, 0)
      await button(panel, '开通开发环境').click()
      await button(panel, '确认开通').click()
      await panel.locator('[aria-current=step]').filter({ hasText: '配置工作区' }).waitFor()
      assert.equal(test.commands, 1)
      test.stage = 'storage'
      await button(panel, '刷新成员').click()
      await panel.locator('[aria-current=step]').filter({ hasText: '准备个人盘' }).waitFor()
      await inspect(panel, 'progress-' + scheme)
      await button(page, '刷新状态').click()
      await heading(page, '正在准备个人盘')
      test.member.home.status = 'FAILED'
      await button(page, '刷新状态').click()
      await heading(page, '个人盘准备失败')
      assert.equal(test.commands, 1)
      assert.deepEqual(test.errors, [])
      console.log('PASS student & admin', width, scheme)
    } finally {
      await panel.context().close()
    }
  } catch (e) {
    console.error(test.errors)
    throw e
  } finally {
    await page.context().close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    for (const width of [1360, 390, 320]) {
      for (const scheme of ['light', 'dark']) await verify(browser, width, scheme)
    }
  } finally {
    await browser.close()
  }
}
main().catch(e => { console.error(e); process.exitCode = 1 })
