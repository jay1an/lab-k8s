// Only opens the QA student's own Files views. The submit button and the
// exact permitted request are controlled by student.cjs.
const assert = require('node:assert/strict')

async function choose(context, form, { name, command, distributed, memory, dataName = name, cpu = 2, cards }) {
  const field = text => form.getByLabel(text, { exact: true })
  const button = (page, text) => page.getByRole('button', {name: text, exact: true})
  const chooseTab = async (label, drive) => {
    const [tab] = await Promise.all([
      context.waitForEvent('page', {timeout: 12000}),
      button(form, '从网盘选择' + label).click(),
    ])
    tab.setDefaultTimeout(15000)
    await tab.locator('#lab-picker').waitFor()
    assert.equal(new URL(tab.url()).origin, 'https://cloud.lab.apple1ab.site')
    assert(await tab.evaluate(() => !window.opener && document.body.scrollWidth <= innerWidth + 1))
    // Both drives may have a folder with this name. Check the selected
    // source as well as the displayed name before using the folder.
    await tab.locator('.pick-drives button[aria-pressed="true"]').waitFor()
    const menu = tab.locator('.pick-drives button')
    assert.deepEqual(await menu.evaluateAll(items => items.map(x => x.dataset.drive)), ['projects','exchange'])
    const source = tab.locator('.pick-drives [data-drive="' + drive + '"]')
    if (await source.getAttribute('aria-pressed') !== 'true') await source.click()
    assert.equal(await source.getAttribute('aria-pressed'), 'true')
    await tab.locator('#pick-list:not([aria-busy])').waitFor()
    assert.equal(await tab.locator('#pick-list').getAttribute('aria-label'),
      drive === 'projects' ? '我的项目' : '我的实验文件')
    return tab
  }
  // The return tab closes when the form accepts the choice, before
  // React necessarily commits the new input. Re-query across renders.
  const applied = async (label, path) => {
    const id = await field(label).getAttribute('id')
    assert(['task-project', 'task-input'].includes(id))
    await form.waitForFunction(([id, expected]) =>
      document.getElementById(id)?.value === expected, [id, path], { polling: 100, timeout: 5000 }
    ).catch(async error => {
      const value = await field(label).inputValue()
      const drive = await field(id === 'task-project' ? '项目目录位置' : '数据目录位置').inputValue()
      console.error('Picker did not apply', id, 'source', drive, 'empty', !value,
        'other drive', value === 'projects/' + name, 'errors', await form.getByRole('alert').count())
      throw error
    })
  }
  const finish = async (tab, label) => {
    await Promise.all([tab.waitForEvent('close'), button(tab, label).click()])
    await form.bringToFront()
  }

  // Use a nested script. An incomplete manual command should not prevent
  // correction; the project root must include its sibling config file.
  const run = field('运行命令')
  await run.fill('python ')
  const project = await chooseTab('项目目录', 'projects')
  await project.locator('.pick-open').filter({hasText: name}).click()
  await project.locator('.pick-open').filter({hasText:'src'}).click()
  await button(project, '使用脚本 fit.py').waitFor()
  assert.equal(await project.locator('#pick-root').inputValue(), name)
  await finish(project, '使用脚本 fit.py')
  await applied('项目目录', 'projects/' + name)
  // A four-card grant deep link already selects torchrun. The picker
  // then inserts only the script path, without a second launcher.
  const paired = (distributed && await button(form, '双机 4 张').getAttribute('aria-pressed') === 'true')
    || (cards === 2 && await field('多卡启动方式').count() && await field('多卡启动方式').inputValue() === 'torchrun')
  assert.equal(await run.inputValue(), paired ? 'src/fit.py' : 'python src/fit.py')
  await run.fill(command)

  const data = await chooseTab('只读数据目录', 'exchange')
  await finish(data, '选用目录 ' + dataName)
  await applied('只读数据目录', dataName)
  assert.equal(await field('数据目录位置').inputValue(), 'exchange')
  assert.equal(await field('只读数据目录').inputValue(), dataName)
  assert.equal(await run.inputValue(), command)
  if (distributed) {
    const group = button(form, '双机 4 张')
    await group.click()
    assert.equal(await group.getAttribute('aria-pressed'), 'true')
    await field('CPU 总计（核）').fill(String(cpu))
    await field('内存总计（GiB）').fill(String(memory))
    await form.getByText('每台分配 ' + cpu / 2 + ' 核 CPU · ' + memory / 2 + ' GiB 内存', {exact: true}).waitFor()
    assert.equal(await run.inputValue(), command.replace(/^python /, ''))
  } else if (cards) {
    await button(form, cards + ' 张').click()
    if (cards === 2) await field('多卡启动方式').selectOption('torchrun')
    await field('CPU（核）').fill(String(cpu))
    await field('内存（GiB）').fill(String(memory))
  }
  await field('最长运行时间（分钟）').fill('5')
  assert(await form.evaluate(() => document.body.scrollWidth <= innerWidth + 1))
}

// The QA student can use Exchange but has no compute-side public libraries.
async function manual(page) {
  const field = text => page.getByLabel(text, { exact: true })
  const command = 'python src/fit.py --data /input --epochs 20'
  await field('项目目录').fill('~/projects/demo')
  await field('运行命令').fill(command)
  const data = field('只读数据目录')
  const denied = page.getByText('没有确认该公共目录的权限，请重新选择数据来源。')
  for (const source of ['datasets', 'models']) {
    const path = '/' + source + '/演示目录'
    await data.fill(path)
    await denied.waitFor()
    assert.equal(await data.inputValue(), path)
    assert.equal(await field('数据目录位置').inputValue(), source)
    assert.equal(await field('运行命令').inputValue(), command)
  }
  await data.fill('/exchange/samples')
  await denied.waitFor({ state: 'hidden' })
  assert.equal(await field('数据目录位置').inputValue(), 'exchange')
  assert.equal(await field('运行命令').inputValue(), command)
  await field('项目目录').fill('/exchange/train.py')
  assert.equal(await field('单个脚本').inputValue(), 'train.py')
  assert.equal(await field('项目目录位置').inputValue(), 'exchange')
  assert.equal(await field('运行命令').inputValue(), 'python train.py')
  assert.equal(await data.inputValue(), '/exchange/samples')
  assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth + 1))
}

// Exercise a cold load without delaying any other user's request. Hold the
// browser's script request until the server-rendered drive buttons are present.
async function chooseWithDelayedScript(context, form, project) {
  const checks = []
  await context.route(/^https:\/\/cloud\.lab\.apple1ab\.site\/custom_apps\/portal_link\/js\/r\d+\/picker\.js(?:\?.*)?$/, async route => {
    const tab = route.request().frame().page()
    const tabs = tab.locator('.pick-drives button')
    try {
      await tabs.first().waitFor({ state: 'attached', timeout: 5000 })
      await tab.waitForFunction(() => [...document.styleSheets].some(sheet =>
        sheet.href?.includes('/portal_link/css/r281/picker.css')), null, { timeout: 5000 })
      checks.push(await tabs.evaluateAll(buttons => buttons.length === 2 && buttons.every(
        button => !button.hasAttribute('aria-pressed') && getComputedStyle(button).visibility === 'hidden')))
    } catch {
      checks.push(false)
    } finally {
      await route.fallback()
    }
  })
  await choose(context, form, project)
  assert.deepEqual(checks, [true, true], 'both drive selectors must wait for their handlers')
}

module.exports = { choose, chooseWithDelayedScript, manual }
