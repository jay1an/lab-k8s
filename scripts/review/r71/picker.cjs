const assert = require('node:assert/strict')

const cloud = 'https://cloud.lab.apple1ab.site'
const listPath = '/apps/portal_link/pick/list'

// The picker only lists names, including the script suggestions. No write
// under the Cloud origin is allowed from this browser.
function routeCloud(route, url) {
  const req = route.request()
  if (url.origin !== cloud) return route.abort()
  if (req.method() === 'POST' && url.pathname.replace('/index.php/', '/') === listPath) return route.continue()
  if (['GET', 'HEAD'].includes(req.method())) return route.continue()
  return route.abort()
}

async function choose({ ctx, form, project, proof, view, spec }) {
  const field = name => form.getByLabel(name, { exact:true })
  async function pick(purpose, label) {
    const [page] = await Promise.all([
      ctx.waitForEvent('page'),
      form.getByRole('button', { name: '从网盘选择' + label }).click(),
    ])
    page.on('pageerror', error => console.log('Cloud error type', error.name))
    page.on('response', r => {
      if (r.request().resourceType() === 'document' || new URL(r.url()).pathname.endsWith(listPath)) {
        console.log('Cloud response', r.status(), r.request().resourceType())
      }
    })
    try {
      await page.locator('#lab-picker').waitFor()
      const url = new URL(page.url())
      assert.equal(url.origin, cloud)
      assert(url.pathname.includes('/apps/portal_link/pick/' + purpose + '/'))
      assert(await page.evaluate(() => !window.opener))
      assert(!url.href.includes(proof))
      await page.locator('#pick-search').fill(project)
      await page.locator('.pick-open').filter({hasText:project}).click()
      const button = page.getByRole('button', {
        name: purpose === 'project' ? '使用脚本 train.py' : '选用目录 训练 样本', exact:true,
      })
      await button.waitFor()
      await view(page, 'cloud-' + purpose)
      await Promise.all([page.waitForEvent('close'), button.click()])
      await form.bringToFront()
    } catch (error) {
      if (!page.isClosed()) {
        const u = new URL(page.url())
        console.log('Picker diagnostic', u.hostname, u.pathname.includes('/pick/'), await page.locator('#lab-picker').count())
      }
      throw error
    }
  }
  assert.equal(await field('项目目录').inputValue(), '')
  await field('运行命令').fill('python example.py ok ' + proof)
  await pick('project', '项目目录')
  assert.equal(await field('项目目录').inputValue(), project)
  assert.equal(await field('项目目录位置').inputValue(), 'exchange')
  assert.equal(await field('运行命令').inputValue(), 'python train.py ok ' + proof)
  assert.equal(await form.getByText('已找到', {exact:true}).count(), 1)
  const install = form.getByRole('checkbox', {name:/requirements/})
  assert(!await install.isChecked())
  await install.check()
  await field('最长运行时间（分钟）').fill('5')
  await pick('input', '只读数据目录')
  assert.equal(await field('数据目录位置').inputValue(), 'project')
  assert.equal(await field('只读数据目录').inputValue(), '训练 样本')
  assert.equal(await form.locator('#task-input-location bdi').textContent(), '/exchange/' + spec.input)
  await view(form, 'selected')
  console.log('PASS real Nextcloud navigation, script selection, private nested data, and reviewed form')
}

module.exports = { choose, routeCloud }
