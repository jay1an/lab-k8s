const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict')
const { chromium, chrome } = require('../local/browser/launch.cjs').browserTools()
const {cookies,base,mount,preview,user,folder,pages,widths,dark,no_screens,scale,strict,assets,paper_revision} = JSON.parse(fs.readFileSync(0,'utf8'))
const routes={exchange:'/apps/files/files?dir='+encodeURIComponent('/'+mount), papers:'/apps/lab_papers/',add:'/apps/lab_papers/',
  detail:'/apps/lab_papers/',people:'/apps/lab_papers/',fromfiles:'/apps/files/files?dir=%2Fdatasets',
  datasets:'/apps/lab_library/datasets',models:'/apps/lab_library/models',files:'/apps/files/files'}
for (const view of ['review','students']) {
  routes[view]='/apps/user_oidc/login/1?redirectUrl='+encodeURIComponent('/apps/lab_papers/?view='+view)
}
const paperDir='deploy/coder-candidate/r45/thesis/lab_papers'
const appDirs={lab_papers:paperDir,lab_library:'deploy/platform/nextcloud/library/app'}
function expectedAsset(app, parts) {
  const file = path.join(appDirs[app], ...parts)
  // PHP and browser code roll out independently, so the current checkout
  // may already have a newer UI than the PHP-only step being verified.
  if (app === 'lab_papers' && paper_revision) {
    assert.match(paper_revision, /^[a-f0-9]{40}$/)
    return require('node:child_process').execFileSync('git', ['show', paper_revision + ':' + file])
  }
  return fs.readFileSync(file)
}
const expectAssets=new Set()
function paperAssets() {
  const directory = paperDir + '/js/r46'
  if (paper_revision) assert.match(paper_revision, /^[a-f0-9]{40}$/)
  const names = paper_revision
    ? require('node:child_process').execFileSync('git', ['ls-tree', '--name-only', paper_revision + ':' + directory], {encoding:'utf8'}).trim().split('\n')
    : fs.readdirSync(directory)
  return new Set(['css/r46/workspace.css', ...names.filter(name=>/^[a-z]+\.js$/.test(name)).map(name=>'js/r46/'+name)])
}
const paperFiles = paperAssets()

// Check the loaded URL as well as its bytes. A fresh browser alone cannot
// detect an old version key that leaves returning users with stale modules.
function paperAssetKey() {
  if (!assets || preview || !paper_revision) return null
  const template = expectedAsset('lab_papers', ['templates','workspace.php'])
  if (!template.includes('WorkspaceAssets::register')) return null // R95
  const {createHash} = require('node:crypto')
  const hash = createHash('sha256')
  for (const file of [...paperFiles].sort()) {
    const body = expectedAsset('lab_papers', file.split('/'))
    hash.update(path.basename(file) + '\0').update(createHash('sha256').update(body).digest())
  }
  return '?v=' + hash.digest('hex').slice(0,20)
}
const paperKey = paperAssetKey()
if(pages.some(key=>['papers','add','detail','people'].includes(key))) {
  for (const file of paperFiles) expectAssets.add('lab_papers/' + file)
}
if(pages.some(key=>['models','datasets'].includes(key))) {
  expectAssets.add('lab_library/js/r59/library.js').add('lab_library/css/r59/library.css')
}
if(pages.includes('fromfiles'))expectAssets.add('lab_library/js/files.js')
async function checkDetail(page) {
  if(user!=='b')await page.getByRole('button',{name:user==='admin'?'档案库':'待我审核',exact:true}).click()
  if(user==='teacher') {
    const tab=page.locator('.lp-item,.lp-no-items,.lp-list-pane .lp-empty').first()
    await tab.waitFor()
    if(!await page.locator('.lp-item').count()){
      console.log('No pending advisor items')
      return
    }
  }
  const view=page.locator('.lp-detail')
  if(!await view.isVisible())await page.locator('.lp-item').first().click()
  await view.locator('.lp-meta-grid dt').first().waitFor()
  const actionCount=await view.getByRole('button',{name:'撤回并编辑'}).count()
  const pending=await view.locator('.lp-chip').filter({hasText:'待导师审核'}).count()
  console.log(user,'review pending / can withdraw',pending,actionCount)
  if(user==='b'&&strict&&pending)assert.equal(actionCount,1)
  const geometry=await view.locator('.lp-meta-grid').evaluate(grid=>{
    const diffs=Array.from(grid.querySelectorAll('dt'),label=>{
      const a=label.getBoundingClientRect(),b=label.nextElementSibling.getBoundingClientRect()
      return {x:Math.abs(a.left-b.left),y:b.top-a.bottom,ok:a.width>1&&b.width>1}
    })
    return {cells:diffs.length,delta:Math.max(...diffs.map(d=>d.x)),gap:Math.min(...diffs.map(d=>d.y)),visible:diffs.every(d=>d.ok)}
  })
  console.log(user,'detail layout',geometry)
  if(strict)assert(geometry.visible&&geometry.cells>=2&&geometry.delta<=1&&geometry.gap>=0,'metadata not aligned')
}
async function run(){
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
      ...(fs.existsSync('target/review-fonts/fonts.conf') ? {FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'} : {})},
    args:['--disable-http2','--host-resolver-rules=MAP cloud.lab.apple1ab.site 192.168.1.206','--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  try{
    const ctx=await browser.newContext({serviceWorkers:'block',deviceScaleFactor:scale||1,locale:'zh-CN',timezoneId:'Asia/Shanghai',
      reducedMotion:'reduce',colorScheme:dark?'dark':'light'})
    await ctx.addCookies(cookies)
    const failures=[],replaced=new Set()
    await ctx.route('**/*',route=>{
      const req=route.request(),u=new URL(req.url())
      if(u.origin!==base||!['GET','HEAD','PROPFIND','REPORT'].includes(req.method()))return route.abort()
      const asset=/^\/(?:custom_apps|apps)\/lab_papers\/(css\/r46\/workspace\.css|js\/r46\/[a-z]+\.js)$/.exec(u.pathname)
      if(preview&&asset&&paperFiles.has(asset[1])){
        replaced.add(asset[1])
        return route.fulfill({path:path.resolve(paperDir,asset[1])})
      }
      return route.continue()
    })
    const page=await ctx.newPage()
    const reads=[]
    if(assets)page.on('response',r=>{
      const url=new URL(r.url())
      if(url.origin!==base||r.status()!==200)return
      const name=url.pathname.replace(/^\/(?:custom_apps|apps)\//,'')
      if(!expectAssets.has(name))return
      const [app,...parts]=name.split('/')
      if(app==='lab_papers' && paperKey && paperKey!==url.search) failures.push([name,'cache key mismatch'])
      reads.push(r.body().then(data=>{
        if(!expectedAsset(app,parts).equals(data))failures.push([name,'asset mismatch'])
        expectAssets.delete(name)
      }).catch(()=>failures.push([name,'asset unreadable'])))
    })
    page.on('pageerror',error=>failures.push(error.name))
    page.setDefaultTimeout(13000)
    for(const key of pages)for(const width of widths){
      await page.setViewportSize({width,height:width>=1024?820:844})
      const folderView=['exchange','files','fromfiles'].includes(key)
      const expectedDir=key==='exchange'?mount:key==='fromfiles'?'datasets':''
      const dav=folderView?page.waitForResponse(r=>r.request().method()==='PROPFIND'&&r.status()===207&&
        new RegExp('/remote[.]php/dav/files/[^/]+/'+expectedDir+'/?$').test(decodeURIComponent(new URL(r.url()).pathname))).catch(()=>null):null
      const res=await page.goto(base+routes[key],{waitUntil:'domcontentloaded'})
      assert.equal(res.status(),200)
      if(folderView){
        assert(await dav,'folder not resolved')
        if(key==='exchange')await page.getByText(mount,{exact:true}).first().waitFor({state:'visible'})
        if(key==='fromfiles'){
          const link=page.locator('#lab-library-files-link')
          await link.waitFor()
          const href=await link.getAttribute('href')
          assert.equal(new URL(href,base).href,base+routes.datasets)
        }else assert.equal(await page.locator('#lab-library-files-link').count(),0)
      }else if(key==='students'||key==='review'){
        const tabs = page.locator('#lab-papers-r46 .lp-tabs')
        await tabs.getByRole('button', {name:'待我审核', exact:true}).waitFor()
        assert.equal(user, 'teacher')
        const selected = key==='students'?'我的学生':'待我审核'
        await tabs.locator('[aria-pressed="true"]').filter({hasText: selected}).waitFor()
        await page.locator('#lab-papers-r46 .lp-refresh:enabled').waitFor({state:'attached'})
        assert.equal(await page.locator('.lp-header .lp-banner-error').count(),0)
        if(key==='students') {
          const names=page.locator('#lab-papers-r46 .lp-students li')
          await names.first().waitFor()
          assert(await names.count() > 0)
          assert.equal(await page.locator('.lp-detail,.lp-list-pane').count(),0)
        }
      }else if(['add','papers','detail','people'].includes(key)){
        await page.getByText('论文归档',{exact:true}).last().waitFor({state:'visible'})
        if (key === 'add') {
          await page.getByRole('button', { name: '新建论文' }).first().click()
          await page.locator('dialog[open] .lp-step').nth(2).waitFor()
        }
        if(key==='detail')await checkDetail(page)
        if(key==='people')await page.getByRole('button',{name:'师生管理',exact:true}).click()
        if(strict) {
          await page.locator('#lab-papers-r46 .lp-refresh:enabled').waitFor({state:'attached'})
          assert.equal(await page.locator('.lp-header .lp-banner-error').count(),0,'app load failed')
          if(key==='add')await page.locator('dialog textarea[name=title]').waitFor()
          if(key==='people')await page.locator('.lp-section h2').filter({hasText:'师生管理'}).waitFor()
        }
      }else if(user==='teacher'){
        await page.locator('#lab-library-denied').waitFor()
        assert.equal(await page.locator('#lab-library-upload:enabled').count(),0)
      }else{
        await page.waitForSelector('#lab-library-upload:enabled')
        if(strict){
          await page.waitForSelector('#lab-library-empty:not([hidden]),#lab-library-list:not([hidden])')
          assert.equal(await page.locator('#lab-library-upload-folder:enabled').count(),1)
        }
      }
      if (strict && user === 'qa' && key === 'add' && width === widths.at(-1)
        && (preview || assets) && paperFiles.has('js/r46/preview.js')) {
        await require('./pdf.cjs').checkReader(page)
      }
      await page.evaluate(()=>document.fonts.ready)
      await page.waitForTimeout(730)
      const overflow = await page.evaluate(() => {
        const panels = document.querySelectorAll(
          '#lab-library-app, #lab-papers-r46, .lp-detail, .lp-meta-grid, .ll-wrap, .lp-columns, ' +
          'dialog[open], .lp-dialog-body, .lp-dialog-footer, .lp-dialog-actions',
        )
        return Math.max(document.body.scrollWidth - innerWidth, document.documentElement.scrollWidth - innerWidth,
          ...Array.from(panels, el => el.scrollWidth - el.clientWidth))
      })
      console.log(user,key,width,'overflow',overflow)
      if(overflow>1)failures.push([key,width,'width'])
      if(!no_screens&&!folderView&&user==='qa')await page.screenshot({path:path.join(folder,key+'-'+width+'.png')})
    }
    if(preview)assert.deepEqual(replaced,paperFiles,'incomplete paper preview')
    if(assets) {
      await Promise.all(reads)
      assert.deepEqual([...expectAssets],[],'missing Cloud assets')
    }
    assert.deepEqual(failures,[])
  }finally{await browser.close()}
}
run().catch(err=>{console.error(err.name,err.message.slice(0,150));process.exitCode=1})
