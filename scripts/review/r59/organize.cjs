// Inspect a finished QA run. Never open the Cloud link, start a workspace,
// execute a command or log task identifiers or project contents.
const assert = require('node:assert/strict')

module.exports = async function checkTrainingFiles(page) {
  const link = page.getByRole('link', {name:/^整理文件/}).first()
  await link.waitFor()
  const target = new URL(await link.getAttribute('href'), page.url())
  assert.ok(target.origin === new URL(page.url()).origin && target.hash === '#files')
  assert.ok(/^\/lab\/training\/[0-9a-f-]{36}$/.test(target.pathname))
  const path = '~/LabRuns/' + target.pathname.split('/').at(-1) + '/'
  await link.click()
  const panel = page.locator('#files')
  await panel.getByRole('heading', {name:'本次任务目录'}).waitFor()
  await panel.getByText(path, {exact:true}).waitFor()
  await panel.getByRole('button', {name:'复制查看命令'}).waitFor()
  assert.ok(await panel.evaluate(el => el.getBoundingClientRect().top < window.innerHeight))
  assert.equal(await panel.getByRole('button', {name:/删除|清空/}).count(), 0)
  await panel.getByRole('button', {name:'返回训练结果'}).click()
  await panel.getByText(path + 'project', {exact:true}).waitFor()
  await panel.getByRole('button', {name:'整理文件'}).click()
  await panel.getByText(path, {exact:true}).waitFor()
  console.log('PASS finished run, task root, read-only size command and project switch. No file access.')
}
