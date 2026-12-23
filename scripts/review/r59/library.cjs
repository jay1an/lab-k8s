const assert = require('node:assert/strict')
const path = require('node:path')
const load = require('node:module').createRequire(process.cwd() + '/target/sso-browser.VJsZ5H3b/package.json')
const {chromium} = load('playwright-core'), chrome = load('@sparticuz/chromium')
const reader = require('node:readline').createInterface({input:process.stdin})
const stream = reader[Symbol.asyncIterator]()
async function publish() {
  console.log('PUBLISH')
  assert.equal((await stream.next()).value, 'DONE')
}
const file = (name, content) => ({name, buffer:Buffer.from(content), mimeType:'application/octet-stream'})

async function run() {
  const {base,cookies,out,root} = JSON.parse((await stream.next()).value)
  assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/)
  const browser = await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...process.env,FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'},
    args:[...chrome.args, '--no-proxy-server']})
  try {
    const ctx = await browser.newContext({locale:'zh-CN',serviceWorkers:'block',reducedMotion:'reduce'})
    await ctx.addCookies(cookies)
    const page = await ctx.newPage()
    page.setDefaultTimeout(19000)
    const errors = []
    page.on('pageerror',e=>errors.push(e.name))
    const find = id => page.locator('#lab-library-'+id)
    const pick = async (files, folder = false) => {
      const [chooser] = await Promise.all([page.waitForEvent('filechooser'),find(folder?'upload-folder':'upload').click()])
      await chooser.setFiles(files)
    }
    const button = name => page.getByRole('button',{name,exact:true})
    const progress = status => find('results').locator('[data-state="'+status+'"]')
    async function waitCount(state,count) {
      const end = Date.now()+19000
      while(Date.now()<end) {
        if(await progress(state).count()===count) return
        await page.waitForTimeout(120)
      }
      console.log('Current queue', (await find('results').innerText()).slice(0,190))
      assert.equal(await progress(state).count(),count,state)
    }
    async function shot(label,width) {
      await page.setViewportSize({width, height:820})
      await page.evaluate(()=>document.fonts.ready)
      await page.waitForTimeout(90)
      const overflow = await page.evaluate(()=>['#lab-library-app','.ll-wrap','.ll-tools','#lab-library-queue','#lab-library-results','.ll-confirm']
        .filter(q=>{const el=document.querySelector(q);return !!el && el.scrollWidth>el.clientWidth+1}))
      assert.deepEqual(overflow,[])
      await page.screenshot({path:path.join(out,label+'-'+width+'.png')})
    }
    let initCount = 0, second = 0, loseComplete = false, lost = 0
    await ctx.route('**/*',async route=>{
      const url = new URL(route.request().url())
      if (url.origin !== base) return route.abort()
      if (url.pathname.endsWith('/api/init')) initCount++
      if (url.pathname.endsWith('/api/chunk') && url.searchParams.get('index')==='1' && ++second<=3) {
        return route.fulfill({status:503,json:{error:'分片暂不可用'}})
      }
      if (url.pathname.endsWith('/api/complete') && loseComplete && !lost) {
        lost++
        const res = await route.fetch()
        assert.equal(res.status(), 200)
        return route.abort()
      }
      return route.continue()
    })
    const visit = async library=>{
      await page.goto(base+'/index.php/apps/lab_library/'+library,{waitUntil:'domcontentloaded'})
      await page.waitForSelector('#lab-library-upload:enabled')
    }
    await visit('datasets')
    await find('list').getByText('sample.txt').waitFor()
    await shot('list',1360)
    await shot('list',320)
    await find('search').fill('nosuchentry')
    await button('清除搜索').click()
    await find('destination').locator('summary').click()
    await find('subdir').fill('批次 & 1/v2')
    await pick([file('first.bin',Buffer.alloc(5242880+3,97)),file('second.txt','again')])
    await find('list').getByText('example',{exact:true}).click()
    await find('list').getByText('示例.csv').waitFor()
    await waitCount('interrupted',1)
    await waitCount('ready',1)
    assert.equal(initCount,2)
    await shot('interrupted',390)
    await button('继续上传').click()
    await waitCount('ready',2)
    assert.equal(second,4)
    assert.equal(initCount,2)
    await page.reload({waitUntil:'domcontentloaded'})
    await waitCount('ready',2)
    await publish()
    await waitCount('published',2)
    console.log('PASS multi-file destination, interrupted transfer, resume and tab reload')
    await find('breadcrumb').getByText('datasets').click()
    await find('list').getByText('sample.txt').waitFor()
    await pick([file('sample.txt','new')])
    await waitCount('ready',1)
    await publish()
    await waitCount('conflict',1)
    await shot('conflict',390)
    await button('重试').click()
    await waitCount('ready',1)
    await publish()
    await waitCount('conflict',1)
    await page.reload({waitUntil:'domcontentloaded'})
    await waitCount('conflict',1)
    await button('换名发布').click()
    await page.getByLabel('新文件名').fill('另存.txt')
    await button('确认发布').click()
    await waitCount('ready',1)
    await publish()
    await waitCount('published',1)
    assert.equal(initCount,3)
    const [download] = await Promise.all([page.waitForEvent('download'),find('list').getByText('另存.txt').click()])
    assert.equal(download.suggestedFilename(),'另存.txt')
    assert.equal(require('node:fs').readFileSync(await download.path(),'utf8'),'new')
    console.log('PASS conflict retry, rename after reload without resending and real DAV download')
    await pick(root,true)
    await shot('confirm',320)
    await button('取消').click()
    assert.equal(initCount,3)
    await pick(root,true)
    await button('确认上传').click()
    await waitCount('ready',3)
    assert.equal(initCount,6)
    await publish()
    await waitCount('published',4)
    await find('clear').click()
    await find('list').getByText('测试集 #1').click()
    await find('list').getByText('train').click()
    await find('list').getByText('标签.txt').waitFor()
    const link = new URL(await find('files').getAttribute('href'), base)
    assert.equal(link.searchParams.get('dir'),'/datasets/测试集 #1/train')
    await page.goBack()
    await find('list').getByText('readme').waitFor()
    console.log('PASS folder confirm, structure, Unicode nested link and back navigation')
    await visit('datasets')
    loseComplete = true
    await pick([file('after-timeout.txt','one')])
    await waitCount('ready',1)
    assert.equal(lost,1)
    await publish()
    await waitCount('published',1)
    assert.equal(initCount,7)
    console.log('PASS lost complete response reconciled without re-upload')
    await visit('models')
    await find('list').getByText('new',{exact:true}).click()
    await find('empty').waitFor()
    await shot('empty',1360)
    await shot('empty',390)
    await pick([file('小模型.bin','model')])
    await waitCount('ready',1)
    await publish()
    await waitCount('published',1)
    await find('list').getByText('小模型.bin').waitFor()
    assert.equal(initCount,8)
    assert.deepEqual(errors,[])
    console.log('PASS models, 320/390/1360 browser layout, no script failures')
  } finally { await browser.close() }
}
run().catch(e=>{console.error(e.name,e.message.slice(0,470),e.stack.split('\n').filter(s=>s.includes('library.cjs')).join(' '));process.exitCode=1}).finally(()=>reader.close())
