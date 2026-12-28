// Exercise two independent administrator views against one isolated member.
// Use the editor served by the browser build and the real PostgreSQL store.
const assert = require('node:assert/strict')

function editor(page) {
  const panel = page.locator('form.member-settings')
  const save = panel.getByRole('button', { name: '保存额度' })
  const reason = panel.getByLabel(/变更原因/)
  return {
    cpu: panel.getByLabel(/CPU 上限/),
    memory: panel.getByLabel(/内存上限/),
    reason,
    save,
    async submit(status, limits) {
      const result = page.waitForResponse(r => r.request().method() === 'PATCH' && r.url().includes('/admin/users/'))
      await save.click()
      const response = await result
      assert.match(new URL(response.url()).pathname, /\/admin\/users\/[^/]+\/settings$/)
      const body = response.request().postDataJSON()
      assert.deepEqual(body.limits, limits)
      assert(body.expected_revision)
      assert.equal(response.status(), status)
      const data = await response.json()
      if (status === 409) {
        assert.equal(data.details.reason, 'settings_changed')
        await panel.getByText('成员设置已更新').waitFor()
        assert(await save.isDisabled())
      } else {
        assert.notEqual(data.settings_revision, body.expected_revision)
        const saved = panel.getByText('已保存', { exact: true })
        await saved.waitFor()
        assert(await saved.evaluate(el => {
          const box = el.getBoundingClientRect()
          const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)
          return box.top >= 0 && box.bottom <= innerHeight && el.contains(hit)
        }), 'save result should be visible without scrolling')
      }
      return data
    },
  }
}

async function memberSettings(browser, original, { open, inspect }) {
  const other = await open(browser, 'admin', 390)
  await other.goto(original.url())
  for (const page of [original, other]) {
    const manual = page.getByText('账号与额度设置', { exact: true })
    await manual.waitFor()
    await manual.click()
  }
  const left = editor(original)
  const right = editor(other)
  const cpu = Number(await right.cpu.inputValue())
  const memory = Number(await left.memory.inputValue())
  assert(cpu > 0 && memory > 0)
  const cpuEdit = { cpu_millicores: Math.round(cpu * 1000) + 1 }
  const cpuText = String(cpuEdit.cpu_millicores / 1000)
  const memoryEdit = { memory_bytes: (memory + 2) * 1024 ** 3 }
  await right.cpu.fill(cpuText)
  await right.reason.fill('增加代码编译额度')
  await left.memory.fill(String(memory + 2))
  await left.reason.fill('调整项目内存')
  const first = await left.submit(200, memoryEdit)
  await right.submit(409, cpuEdit)
  const keep = other.getByRole('button', { name: '保留我的修改' })
  await keep.waitFor()
  assert.equal(await right.cpu.inputValue(), cpuText)
  assert.equal(await right.reason.inputValue(), '增加代码编译额度')
  for (const width of [320, 390, 1360]) {
    await other.setViewportSize({ width, height: 900 })
    await inspect(other, 'member-settings-conflict-' + width)
  }
  await keep.click()
  assert.equal(await right.memory.inputValue(), String(memory + 2))
  assert.equal(await right.reason.inputValue(), '增加代码编译额度')
  await other.setViewportSize({ width: 320, height: 342 })
  const second = await right.submit(200, cpuEdit)
  await inspect(other, 'member-settings-saved-320')
  assert.deepEqual(second.limits, { ...first.limits, ...cpuEdit })
  await original.reload()
  await original.getByText('账号与额度设置', { exact: true }).click()
  assert.equal(await left.cpu.inputValue(), cpuText)
  assert.equal(await left.memory.inputValue(), String(memory + 2))
  assert.equal(await left.reason.inputValue(), '')
  console.log('PASS separate admin editors: 200, 409, explicit review, 200. CPU and memory persisted, home unchanged.')
  await other.close()
}

module.exports = { memberSettings }
