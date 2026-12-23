// Run only inside the read-only QA browser in r59/portal.cjs.
const assert = require('node:assert/strict')

module.exports = async function draft(page) {
  const field = name => page.getByLabel(name, { exact: true })
  const project = '项目/样例七'
  const command = 'python train.py --name "样例七" --epochs 9'
  const resume = page.getByRole('link', { name: '继续填写', exact: true })
  async function menu() {
    const open = page.getByRole('button', { name: '打开导航' })
    if (await open.isVisible()) await open.click()
    return page.locator('.sidebar:visible')
  }

  await field('项目目录').fill(project)
  await field('运行命令').fill(command)
  await field('最长运行时间（分钟）').fill('35')
  const nav = await menu()
  const files = nav.getByRole('link', { name: /我的实验文件/ })
  await files.waitFor()
  const url = new URL(await files.getAttribute('href'))
  assert.equal(url.origin, 'https://cloud.lab.apple1ab.site')
  assert.equal(await files.getAttribute('target'), '_blank')
  await nav.locator('a.nav-link[href="/lab/grants"]').click()
  await page.waitForURL('**/lab/grants')
  await (await menu()).getByRole('link', { name: '总览', exact: true }).click()
  await page.waitForURL(url => ['/lab', '/lab/'].includes(url.pathname))
  await resume.click()
  assert.equal(await field('项目目录').inputValue(), project)
  assert.equal(await field('运行命令').inputValue(), command)
  assert.equal(await field('最长运行时间（分钟）').inputValue(), '35')
  assert.equal(await page.evaluate(() => [location.href, JSON.stringify(sessionStorage), JSON.stringify(localStorage)]
    .some(value => value.includes('样例七') || value.includes(encodeURIComponent('样例七')))), false)
  await page.locator('.task-back').click()
  await resume.click()
  assert.equal(await field('项目目录').inputValue(), project)
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('link', { name: '新建任务', exact: true }).click()
  assert.equal(await field('项目目录').inputValue(), '')
  console.log('PASS account-scoped shortcut, quota detour, resume and discard')
}
