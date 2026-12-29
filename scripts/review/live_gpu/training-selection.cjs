// Only opens the QA student's own Files views. The submit button and the
// exact permitted request are controlled by student.cjs.
const assert = require('node:assert/strict')

async function choose(context, form, { name, command }) {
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
    const menu = tab.locator('.pick-drives button')
    assert.deepEqual(await menu.evaluateAll(items => items.map(x => x.dataset.drive)), ['projects','exchange'])
    const source = tab.locator('.pick-drives [data-drive="' + drive + '"]')
    if (await source.getAttribute('aria-pressed') !== 'true') await source.click()
    return tab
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
  assert.equal(await field('项目目录').inputValue(), 'projects/' + name)
  assert.equal(await run.inputValue(), 'python src/fit.py')
  await run.fill(command)

  const data = await chooseTab('只读数据目录', 'exchange')
  await finish(data, '选用目录 ' + name)
  assert.equal(await field('数据目录位置').inputValue(), 'exchange')
  assert.equal(await field('只读数据目录').inputValue(), name)
  assert.equal(await run.inputValue(), command)
  await field('最长运行时间（分钟）').fill('5')
  assert(await form.evaluate(() => document.body.scrollWidth <= innerWidth + 1))
}

module.exports = { choose }
