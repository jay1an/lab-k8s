// Render the inspected catalog with a synthetic account. The application has
// no access to the cluster, package repositories or a real user's projects.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const { launchPreview } = require('./launch.cjs')
const { portalPage } = require('./portal.cjs')
const { setup } = require('./student.cjs')
const inventory = require('../../../../web/lab-portal/src/lib/workspace_components.json')
const profiles = require('../../../../deploy/workspace-templates/profiles.json')
const [dist, out] = process.argv.slice(2)

function catalog(student) {
  const images = inventory.map(entry => {
    const { template_slug, template_version_id, environment, pool, jupyter } = entry
    const profile = profiles[template_slug]
    const label = pool !== 'cpu' ? 'GPU · PyTorch' : jupyter ? 'CPU 通用 · JupyterLab' : 'CPU · VS Code'
    return {
      template_slug, template_version_id, environment, pool, jupyter, label,
      default: environment === profile.default_environment, gpu_type_ids: profile.approved_gpu_type_ids || [],
      max_gpu_cards: profile.available_gpu_count,
    }
  })
  student.values['/workspace-images'] = { items: images }
  student.values['/environments'] = { items: images.map((item, i) => ({
    environment_id: item.environment, name: item.label, versions: [{
      version_id: 'v' + i, status: 'published', image_ref: 'test@' + inventory[i].image_digest,
      coder_template_version_id: item.template_version_id,
      creation_options: [{...item, coder_environment_value: item.environment}],
    }],
  })) }
  student.values['/personal-images/capabilities'] = {enabled: false}
  student.values['/image-requests'] = {items: []}
}

async function check(browser, width, scheme) {
  const student = setup()
  catalog(student)
  const {page, open, capture, close, errors} = await portalPage(browser, {dist, out, width, scheme, respond: student.respond})
  try {
    await open('/environments')
    const rows = page.locator('.env-row')
    await rows.nth(inventory.length - 1).waitFor()
    await page.getByRole('link', {name: /版本记录/}).first().waitFor()
    assert.equal(await rows.count(), inventory.length)
    await capture('environment-catalog')
    const cards = page.getByRole('dialog')
    for (const [index, image] of inventory.entries()) {
      const row = rows.nth(index)
      assert.ok((await row.innerText()).includes('Python ' + image.tools.Python))
      await row.getByRole('button', { name: /组件与版本/ }).click()
      const list = cards.locator('.env-packages')
      assert.equal(await list.locator('dt').count(), Object.keys(image.packages).length)
      if (image.tools.CUDA) {
        await capture('environment-details')
        await cards.getByRole('searchbox').fill('TORCH')
        await cards.getByText('torch', {exact:true}).waitFor()
        assert.ok((await list.innerText()).includes(image.tools.PyTorch))
      }
      await page.keyboard.press('Escape')
      await cards.waitFor({state:'detached'})
    }
    await page.getByRole('button', {name:'自定义环境'}).click()
    const textbox = cards.getByRole('textbox', {name:'额外的 Python 包'})
    const file = cards.locator('input[type=file]')
    await file.setInputFiles({name:'requirements.txt',mimeType:'text/plain',buffer:Buffer.from('numpy>=2, <3\npandas')})
    await cards.getByText("python -m pip install 'numpy>=2,<3' 'pandas'").waitFor()
    await capture('environment-custom')
    const [download] = await Promise.all([page.waitForEvent('download'), cards.getByRole('link', {name:/下载/}).click()])
    assert.equal(download.suggestedFilename(), 'requirements.txt')
    assert.equal(fs.readFileSync(await download.path(), 'utf8'), 'numpy>=2,<3\npandas\n')
    await file.setInputFiles({name:'requirements.txt', mimeType:'text/plain', buffer:Buffer.alloc(65537)})
    await cards.getByRole('alert').waitFor()
    assert.equal(await cards.getByRole('link', {name:/用此基础环境/}).count(), 0)
    await textbox.fill('--index-url invalid')
    await cards.getByRole('alert').waitFor()
    assert.equal(await cards.getByRole('link',{name:/下载/}).count(), 0)
    await textbox.fill('numpy')
    await cards.getByRole('link',{name:/用此基础环境/}).click()
    const selector = page.getByRole('combobox', {name:'基础环境'})
    await selector.waitFor()
    await page.getByRole('region', {name:'项目依赖'}).getByText("python -m pip install 'numpy'").waitFor()
    assert.equal(new URL(page.url()).searchParams.get('environment'), inventory[0].environment)
    await page.getByRole('button', {name:/组件与版本/}).click()
    await cards.getByRole('button', {name:'带上依赖清单'}).click()
    await selector.waitFor()
    assert.ok(!page.url().includes('numpy'))
    await capture('environment-create')
    await page.getByRole('button', {name:/组件与版本/}).click()
    await cards.getByRole('button', {name:'自定义依赖'}).click()
    await textbox.fill('')
    await cards.getByRole('button', {name:'返回创建'}).click()
    assert.equal(await page.getByRole('region', {name:'项目依赖'}).count(), 0)
    console.log('PASS component search, custom requirements and create selection', width, scheme)
  } catch (error) {
    if (errors.length) console.error(errors)
    throw error
  } finally {
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    for (const [width, theme] of [[1360,'dark'], [390,'light'], [320,'dark'], [1024,'light']]) {
      await check(browser, width, theme)
    }
  } finally {
    await browser.close()
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
