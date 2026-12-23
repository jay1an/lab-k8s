// Exercise only the current synthetic task and its journalled CPU workspace.
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict')
const load=require('node:module').createRequire(process.cwd()+'/target/sso-browser.VJsZ5H3b/package.json')
const {chromium}=load('playwright-core'), chrome=load('@sparticuz/chromium')
const {preview,task,name,owner,cookies,resume}=JSON.parse(fs.readFileSync(0,'utf8'))
const base='https://coder.lab.apple1ab.site'
const username='r44qaabf396'
const route='/lab/training/'+task
const dir='LabRuns/'+task+'/project'
const output=process.cwd()+(resume?'/target/r65/':'/target/r64/')
const label=preview?'preview':'live'

async function run(){
  assert.equal(owner,'5453e237-fd55-41db-9610-4eb255ae3283')
  assert(/^[a-f0-9-]{36}$/.test(task) && /^r58-[a-f0-9]{10}$/.test(name))
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
      FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'},
    args:['--disable-http2','--host-resolver-rules=MAP coder.lab.apple1ab.site 192.168.1.206, MAP *.apps.lab.apple1ab.site 192.168.1.206',
      '--no-proxy-server','--disable-quic',...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  let tab,apiRead=false
  try{
    const ctx=await browser.newContext({serviceWorkers:'block',locale:'zh-CN',timezoneId:'Asia/Shanghai',
      viewport:{width:1360,height:900},reducedMotion:'reduce'})
    await ctx.addCookies(cookies)
    let application='', armed=false, sent=false
    const endpoint=resume && base+'/api/v2/workspaces/'+resume.wid+'/builds'
    const permitted=new Set([base, ...['','workspace--'].map(a=>'https://jupyterlab--'+a+name+'--'+username+'.apps.lab.apple1ab.site')])
    await ctx.route('**/*',async r=>{
      const req=r.request(),u=new URL(req.url())
      if(!permitted.has(u.origin)||![base,application].includes(u.origin))return r.abort()
      if(!['GET','HEAD'].includes(req.method())){
        if(!resume||!armed||sent||u.href!==endpoint||req.method()!=='POST')return r.abort()
        try{
          assert(req.headers()['x-csrf-token'])
          assert.deepEqual(req.postDataJSON(),{transition:'start',template_version_id:resume.version})
        }catch{return r.abort()}
        sent=true
      }
      if(preview&&u.origin===base){
        if(req.resourceType()==='document'&&u.pathname.startsWith('/lab/'))return r.fulfill({path:path.join(preview,'index.html')})
        if(/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(u.pathname))return r.fulfill({path:path.join(preview,u.pathname.slice(5))})
      }
      return r.continue()
    })
    ctx.on('response',res=>{
      const u=new URL(res.url())
      if(application&&u.origin===application&&u.pathname.endsWith('/api/contents/'+dir)&&res.status()===200)apiRead=true
    })
    const page=await ctx.newPage()
    page.setDefaultTimeout(22000)
    await page.goto(base+route,{waitUntil:'domcontentloaded'})
    await page.getByText('已完成',{exact:true}).waitFor()
    await page.getByText('~/'+dir,{exact:true}).waitFor()
    await page.locator('pre').filter({hasText:'R58_FINISHED hold'}).waitFor()
    if(resume){
      assert(/^[a-f0-9-]{36}$/.test(resume.wid) && /^[a-f0-9-]{36}$/.test(resume.version))
      const chooser=require('../r65/resume.cjs')
      await page.setViewportSize({width:390,height:844})
      await chooser.cancel(page,output+label+'-select.png',name)
      assert(!sent)
      await page.setViewportSize({width:1360,height:900})
      const start=await chooser.pick(page,name)
      const response=page.waitForResponse(r=>r.url()===endpoint&&r.request().method()==='POST')
      armed=true
      await start.click()
      const r=await response
      armed=false
      assert.equal(r.status(),201)
      const build=await r.json()
      assert(build.workspace_id===resume.wid&&build.workspace_name===name&&build.workspace_owner_id===owner)
      assert(build.transition==='start'&&build.template_version_id===resume.version&&sent)
      assert.equal(page.url(),base+route)
      console.log('PASS selected exact CPU workspace. One start from the task page.')
    }
    const launch=page.getByRole('link',{name:'在 JupyterLab 打开'})
    await launch.waitFor({timeout:resume?135000:55000})
    const url=new URL(await launch.getAttribute('href'))
    assert(!url.search&&!url.hash&&!url.username&&!url.password)
    assert(permitted.has(url.origin))
    assert.equal(url.pathname,(url.origin===base?'/@'+username+'/'+name+'.workspace/apps/jupyterlab':'')+'/lab/tree/'+dir)
    assert.equal(await launch.getAttribute('title'),name)
    await page.screenshot({path:output+label+'-job-output.png',fullPage:true})
    application=url.origin
    ;[tab]=await Promise.all([ctx.waitForEvent('page'),launch.click()])
    const list=tab.locator('.jp-DirListing')
    await list.locator('.jp-DirListing-itemText').filter({hasText:/^result\.pt$/}).first().waitFor({timeout:45000})
    for(const file of ['result.json','train.py','requirements.txt']){
      await list.locator('.jp-DirListing-itemText').filter({hasText:file}).first().waitFor()
    }
    assert(apiRead)
    assert.equal(new URL(tab.url()).origin,application)
    console.log('PASS task output opens the exact JupyterLab folder, checkpoint, JSON and project files')
    await tab.screenshot({path:output+label+'-lab-output.png'})
    await tab.close()
    await page.bringToFront()
    await page.setViewportSize({width:390,height:844})
    await require('./taskflow.cjs').checkTheme(page,'dark')
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await page.screenshot({path:output+label+'-job-mobile.png',fullPage:true})
  }catch(e){
    if(resume)console.log('Viewer check failed',e.name,e.stack?.match(/resume\.cjs:(\d+)/)?.[1]||'')
    if(tab&&!tab.isClosed()){
      // Never report query strings or browser session values.
      console.log('Output check',apiRead?'folder loaded':'folder not loaded','file items',await tab.locator('.jp-DirListing-itemText').count())
      await tab.screenshot({path:output+label+'-lab-check.png'}).catch(()=>{})
    }
    throw e
  }finally{await browser.close()}
}
run().catch(e=>{console.log('Output verification failed',e.name,e.stack?.split('\n').find(v=>v.includes('output.cjs:'))?.split('output.cjs:').pop());process.exitCode=1})
