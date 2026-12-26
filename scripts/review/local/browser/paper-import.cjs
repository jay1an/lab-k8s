// Only the fixture is prepared via DAV. Exercise the source selection, parent
// navigation, folder preview, copy, and duplicate handling in the real dialog.
const assert = require('node:assert/strict')

async function verifyImport(page, fixture, dialog, width, screenshot) {
  assert.match(fixture.base, /^http:\/\/127\.0\.0\.1:\d+$/)
  const name = '实验日志 ' + width
  const file = '观测值 #1.csv'
  const base = fixture.base + '/remote.php/dav/files/student/'
  async function fixtureWrite(method, parts, body) {
    const response = await fetch(base + parts.map(encodeURIComponent).join('/'), {
      method, body, redirect:'error', headers:{
        authorization:'Basic '+Buffer.from('student:'+fixture.password).toString('base64'),
      },
    })
    assert.ok((method === 'MKCOL' ? [201,405] : [201,204]).includes(response.status),
      'fixture setup ' + method + ' ' + response.status)
  }
  await fixtureWrite('MKCOL',[name])
  await fixtureWrite('MKCOL',[name,name])
  await fixtureWrite('PUT',[name,name,file],'run,epoch\n1,2\n')

  await dialog.getByRole('button',{name:'从网盘选取'}).click()
  const source = dialog.getByRole('button',{name,exact:true})
  await source.click()
  const folder = dialog.locator('.lp-dav-list li').filter({hasText:name})
  await folder.waitFor()
  assert.equal(await folder.count(),1,'folder listed itself')
  await source.click()
  await dialog.locator('.lp-dav-list li').filter({hasText:file}).waitFor()
  assert.equal(await dialog.locator('.lp-dav-list li').count(),1,'file list includes its own parent')
  await dialog.getByRole('button',{name:'上一级'}).click()
  await folder.waitFor()
  await screenshot(page,'picker',width)
  await folder.getByRole('button',{name:'导入文件夹'}).click()
  await dialog.locator('.lp-dav-plan').filter({hasText:'1 个文件'}).waitFor()
  await dialog.getByRole('button',{name:'确认导入'}).click()
  await dialog.locator('.lp-dav-result').filter({hasText:'已导入 1 / 1'}).waitFor()
  await folder.getByRole('button',{name:'导入文件夹'}).click()
  await dialog.getByRole('button',{name:'确认导入'}).click()
  await dialog.locator('.lp-dav-result summary').filter({hasText:'未导入 1'}).click()
  await dialog.locator('.lp-dav-result').filter({hasText:'同名'}).waitFor()
  await dialog.getByRole('button',{name:'关闭',exact:true}).click()
  await dialog.locator('.lp-files li').filter({hasText:file}).waitFor()
  assert.equal(await dialog.locator('.lp-file-row').filter({hasText:file}).count(),1)
  console.log('PASS real Files picker, nested duplicate names, preview and no overwrite', width)
}

module.exports = {verifyImport}
