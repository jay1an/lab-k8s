// The actual portal bundle and Cloud script run in separate browser tabs.
// The two HTTPS origins are local fixtures. No authentication or cluster traffic.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { launchPreview } = require('./launch.cjs')
const { portalPage } = require('./portal.cjs')
const { setup } = require('./student.cjs')
const [dist, out] = process.argv.slice(2)
const cloud = 'https://cloud.lab.apple1ab.site'
const assets = 'deploy/platform/nextcloud/portal_link/'
const read = file => fs.readFileSync(assets + file, 'utf8')

function render(url) {
  const target = new URL(url.searchParams.get('redirectUrl'), cloud)
  const [purpose, ticket] = target.pathname.split('/').slice(-2)
  assert.equal(target.searchParams.get('picker'), '2')
  const drives = target.searchParams.get('sources').split(',')
  assert.ok(drives.includes('projects') && drives.includes('exchange'))
  assert.equal(drives.includes('datasets'), purpose === 'input')
  assert.equal(drives.includes('models'), purpose === 'input')
  return '<!doctype html><meta charset=utf-8><style>body{margin:0;font:14px sans-serif}' +
    read('css/r71/picker.css') + read('css/r281/picker.css') + '</style>' +
    '<div id="lab-picker" data-ticket="' + ticket + '" data-purpose="' + purpose +
    '" data-drive="' + target.searchParams.get('drive') + '"><div class="pick-body">' +
    '<header><h2>项目选择</h2><button id="pick-cancel">取消</button></header><div class="pick-drives">' +
    drives.map(d => '<button data-drive="' + d + '">' + d + '</button>').join('') +
    '</div><div class="pick-tools"><nav id="pick-path"></nav><input id="pick-search"><button id="pick-reload"></button></div>' +
    '<label id="pick-root-field" hidden>项目根目录<select id="pick-root"></select></label>' +
    '<div id="pick-list"></div><button id="pick-more"></button><p id="pick-state"></p>' +
    '<footer><a id="pick-files"></a><button id="pick-select"></button></footer></div></div>' +
    '<script>window.drivesBlocked=[...document.querySelectorAll(".pick-drives button")]' +
    '.every(button=>getComputedStyle(button).visibility==="hidden");window.OC={generateUrl:u=>u};' + read('js/r258/picker.js') + '</script>'
}

function browse(request, owner) {
  const args = new URLSearchParams(request.postData())
  assert.equal(args.get('picker'), '2')
  const drive = args.get('drive')
  const folder = args.get('path')
  const info = { drive, owner, more: false, script: '', requirements: false }
  let names = []
  if (drive === 'datasets') names = ['人脸检测 数据集']
  else if (!folder) names = ['独立.py', '图像识别', '多入口']
  else if (folder === '图像识别') {
    Object.assign(info, { requirements: true, data: true, projectRoot: true, script: 'src/fit.py' })
    names = ['src', 'data', 'configs']
  } else if (folder.endsWith('/src')) {
    info.script = 'fit.py'
    names = ['fit.py']
  } else names = ['fit.py', 'run.py']
  info.items = names.map(name => ({ name, type: name.endsWith('.py') ? 'script' : 'folder' }))
  return info
}

async function scenario(browser, width, scheme) {
  const student = setup()
  student.values['/training/capabilities'].exchange = true
  const { page, open, capture, close, errors } = await portalPage(browser, { dist, out, width, scheme, respond: student.respond })
  await page.context().route(cloud + '/**', route => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.pathname === '/apps/user_oidc/login/1') return route.fulfill({ contentType: 'text/html', body: render(url) })
    if (url.pathname === '/apps/portal_link/pick/list' && req.method() === 'POST') {
      return route.fulfill({ json: browse(req, student.me.subject.coder_user_id) })
    }
    errors.push(url.pathname)
    return route.abort()
  })
  async function picker(input = false) {
    const ready = page.context().waitForEvent('page', { timeout: 5000 })
    await page.getByRole('button', {name: input ? '从网盘选择只读数据目录' : '从网盘选择项目目录'}).click()
    const tab = await ready
    tab.setDefaultTimeout(5000)
    tab.on('pageerror', error => errors.push(error.message))
    await tab.locator('.pick-open').first().waitFor()
    assert.ok(await tab.evaluate(() => window.drivesBlocked &&
      [...document.querySelectorAll('.pick-drives button')].every(button => getComputedStyle(button).visibility === 'visible')))
    return tab
  }
  async function complete(tab, action) {
    await Promise.all([tab.waitForEvent('close'), action.click()])
    await page.bringToFront()
  }
  try {
    await open('/training/new')
    const command = page.getByLabel('运行命令', {exact: true})
    await command.fill('python ')
    const nested = await picker()
    await nested.locator('.pick-open').filter({hasText:'图像识别'}).click()
    await nested.locator('.pick-open').filter({hasText:'src'}).click()
    await nested.getByText('fit.py', {exact:true}).waitFor()
    assert.equal(await nested.locator('#pick-root').inputValue(), '图像识别')
    assert.equal(await nested.locator('#lab-picker').evaluate(e => e.scrollWidth - e.clientWidth), 0)
    await nested.screenshot({path:path.join(out, 'source-' + width + '.png')})
    await complete(nested, nested.getByRole('button',{name:'使用脚本 fit.py'}))
    assert.equal(await page.locator('#task-project').inputValue(), 'projects/图像识别')
    assert.equal(await command.inputValue(), 'python src/fit.py')
    await page.getByText('已找到').waitFor()
    await page.getByText('使用项目中的 data 目录').click()
    const multi = await picker()
    await multi.locator('.pick-open').filter({hasText:'多入口'}).click()
    await multi.locator('.pick-open').filter({hasText:'run.py'}).waitFor()
    await complete(multi, multi.locator('#pick-select'))
    await page.getByText('保留原目录').waitFor()
    assert.equal(await command.inputValue(), '')
    assert.ok(await page.getByRole('button',{name:'提交任务',exact:true}).isDisabled())
    await capture('review-data')
    const data = await picker(true)
    await data.locator('[data-drive="datasets"]').click()
    await complete(data, data.getByRole('button',{name:'选用目录 人脸检测 数据集'}))
    await page.getByText('/datasets/人脸检测 数据集').waitFor()
    await command.fill('python run.py --root /input')
    await capture('manual-nas')
    const single = await picker()
    await complete(single, single.getByRole('button',{name:'使用脚本 独立.py'}))
    await page.getByLabel('单个脚本',{exact:true}).waitFor()
    assert.equal(await command.inputValue(), 'python 独立.py')
    await page.getByText('/datasets/人脸检测 数据集').waitFor()
    await capture('solo')
    const leaf = await picker()
    await leaf.locator('.pick-open').filter({hasText:'图像识别'}).click()
    await leaf.locator('#pick-root').selectOption({label:'只复制选中的脚本'})
    await complete(leaf, leaf.locator('#pick-select'))
    assert.equal(await page.locator('#task-project').inputValue(), 'projects/图像识别/src/fit.py')
    assert.equal(await command.inputValue(), 'python fit.py')
    const directory = await picker()
    await directory.locator('.pick-open').filter({hasText:'图像识别'}).click()
    await directory.locator('.pick-open').filter({hasText:'configs'}).click()
    await directory.locator('.pick-open').filter({hasText:'run.py'}).waitFor()
    await complete(directory, directory.locator('#pick-select'))
    assert.equal(await page.locator('#task-project').inputValue(), 'projects/图像识别')
    assert.equal(await command.inputValue(), '')
    await page.getByText('/datasets/人脸检测 数据集').waitFor()
    const whole = await picker(true)
    await whole.locator('.pick-drives [data-drive="datasets"]').click()
    await complete(whole, whole.getByRole('button', {name:'使用 /datasets', exact:true}))
    assert.equal(await page.locator('#task-input').inputValue(), '/datasets')
    await page.getByText('/datasets', {exact:true}).first().waitFor()
  } finally {
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    await scenario(browser, 1366, 'light')
    await scenario(browser, 390, 'dark')
    console.log('PASS two-tab Cloud roots, switched projects, NAS path, standalone and manual commands')
  } finally { await browser.close() }
}
main().catch(e => { console.error(e); process.exitCode = 1 })
