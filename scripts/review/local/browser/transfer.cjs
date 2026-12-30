// Personal transfer must remain discoverable with neither Cloud directory.
// portalPage intercepts all traffic. No actual workspace or upload is started.
const assert = require('node:assert/strict')
const { portalPage } = require('./portal.cjs')
const { setup } = require('./student.cjs')

async function transfer(browser, options) {
  const { me, drive, values, respond } = setup()
  const owner = me.subject.coder_user_id
  const now = new Date().toISOString()
  const id = crypto.randomUUID()
  const row = {
    id, owner_id: owner, owner_name: me.subject.username, name: 'my-cpu',
    agent_status: 'connected', status: 'running', observed_at: now,
    spec: { cpu_millicores: 2000, memory_bytes: 8 * 2 ** 30 }, base_gpu_cards: 0,
    coder_url: 'https://coder.lab.apple1ab.site/@linxy/my-cpu',
  }
  const editor = { kind: 'jupyterlab', status: 'ready', access_mode: 'direct', href: row.coder_url + '/apps/jupyterlab/' }
  const connection = { workspace_id: id, workspace_status: 'running', items: [editor] }
  values['/workspaces/' + id + '/connections'] = connection
  values['/me/home/backup-settings'] = {
    owner_id: owner, enabled: false, frequency: 'manual', active: null, latest: null,
    target_configured: true, target_state: 'READY', last_confirmed_success_at: now,
    scheduled: { platform_daily: true, state: 'success', observed_at: now, last_success_at: now },
  }
  Object.assign(drive, { projects: false, cloud_exchange: false, exchange_bytes: 0,
    datasets: options.width > 390, models: options.width > 390 })
  me.training_allowance = { standard_cards: 0, max_minutes: 0 }
  values['/training/jobs'].items = []
  const { open, page, capture, close } = await portalPage(browser, { ...options, respond })
  const panel = page.getByRole('region', { name: '工作区文件传输' })
  const link = (name) => panel.getByRole('link', { name })
  async function checkEditor(name, url) {
    const target = link(name)
    await target.waitFor()
    assert.equal(await target.getAttribute('href'), url)
    assert.match(await panel.innerText(), /上传.*右键.*下载/s)
    assert.equal(await panel.locator('a[href*="cloud.lab"]').count(), 0)
  }
  try {
    await open('/storage')
    await link('创建 CPU 工作区').waitFor()
    assert.equal(await link('创建 CPU 工作区').getAttribute('href'), '/lab/workspaces/new?pool=cpu')
    await capture('transfer-first')
    values['/workspaces'].items = [row]
    await open('/storage')
    await checkEditor('打开 JupyterLab', editor.href)
    await capture('transfer-editor')
    await open('/guide')
    const title = page.getByText('在电脑和工作区之间传文件', { exact: true })
    await title.click()
    await checkEditor('打开 JupyterLab', editor.href)
    await title.scrollIntoViewIfNeeded()
    await capture('transfer-help')

    Object.assign(editor, { kind: 'vscode_web', href: row.coder_url + '/apps/code-server/' })
    await open('/storage')
    await checkEditor('打开 VS Code', editor.href)
    editor.href = 'https://invalid.example.org/editor'
    await open('/storage')
    await link('查看工作区连接').waitFor()
    assert.equal(await panel.locator('a[target]').count(), 0)

    Object.assign(row, { status: 'stopped', agent_status: 'disconnected' })
    await open('/storage')
    await link('前往启动工作区').waitFor()
    assert.equal(await link('前往启动工作区').getAttribute('href'), '/lab/workspaces?selected=' + id)
    drive.projects = true
    await open('/storage')
    await page.getByRole('link', { name: '在网盘打开我的项目' }).waitFor()
    assert.equal(await panel.count(), 0)
    console.log('PASS personal transfer including creation, editor links, stopped and Cloud access', options.width)
  } finally {
    await close()
  }
}
module.exports = { transfer }
