// Only the stopped GPU workspace created by this QA run may save a Coder TTL.
const assert=require('node:assert/strict')
const fs=require('node:fs')
const load=require('node:module').createRequire(process.cwd()+'/target/sso-browser.VJsZ5H3b/package.json')
const { chromium }=load('playwright-core'), chrome=load('@sparticuz/chromium')
const { preview, cookies, name, owner, wid, build }=JSON.parse(fs.readFileSync(0,'utf8'))
const base='https://coder.lab.apple1ab.site'
const endpoint=base+'/api/v2/workspaces/'+wid+'/ttl'
const folder=process.cwd()+'/target/r65/'+(preview?'preview':'live')

async function run(){
  assert.equal(owner,'5453e237-fd55-41db-9610-4eb255ae3283')
  assert(/^r59-[a-f0-9]{10}$/.test(name) && /^[0-9a-f-]{36}$/.test(wid))
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
      FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'},
    args:['--disable-http2','--host-resolver-rules=MAP coder.lab.apple1ab.site 192.168.1.206','--no-proxy-server',
      '--disable-quic',...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  let page, armed=false
  const edits=[4,0,1]
  let count=0
  try {
    const ctx=await browser.newContext({serviceWorkers:'block',locale:'zh-CN',timezoneId:'Asia/Shanghai',
      viewport:{width:390,height:844},reducedMotion:'reduce'})
    await ctx.addCookies(cookies)
    await ctx.route('**/*',async r=>{
      const req=r.request(),u=new URL(req.url())
      if(u.origin!==base)return r.abort()
      if(!['GET','HEAD'].includes(req.method())){
        if(!armed||count>=edits.length||req.method()!=='PUT'||u.href!==endpoint||!req.headers()['x-csrf-token'])return r.abort()
        try { assert.deepEqual(req.postDataJSON(),{ttl_ms:edits[count]*3600000||null}) } catch { return r.abort() }
        count++
        armed=false
      }
      if(preview){
        if(req.resourceType()==='document'&&u.pathname.startsWith('/lab/'))return r.fulfill({path:preview+'/index.html'})
        if(/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(u.pathname))return r.fulfill({path:preview+u.pathname.slice(4)})
      }
      return r.continue()
    })
    page=await ctx.newPage()
    page.setDefaultTimeout(15000)
    await page.goto(base+'/lab/workspaces?selected='+wid,{waitUntil:'domcontentloaded'})
    const row=page.locator('article.workspace-card').filter({has:page.getByText(name,{exact:true})})
    const dialog=page.getByRole('dialog',{name:'修改自动停止时间'})
    const field=dialog.getByRole('combobox',{name:'自动停止'})
    const save=dialog.getByRole('button',{name:'保存',exact:true})
    const edit=hours=>row.getByRole('button',{name:'修改自动停止时间，当前'+(hours?'启动 '+hours+' 小时后':'手动停止'),exact:true})
    async function check(hours){
      await edit(hours).waitFor()
      const result=await page.evaluate(async wid=>{
        const res=await fetch('/api/v2/workspaces/'+wid,{cache:'no-store'})
        const w=await res.json()
        return [w.id,w.owner_id,w.latest_build.id,w.latest_build.status,w.ttl_ms||null]
      },wid)
      assert.deepEqual(result,[wid,owner,build,'stopped',hours*3600000||null])
    }
    await check(2)
    await edit(2).click()
    assert(await save.isDisabled())
    await field.selectOption('8')
    await page.keyboard.press('Escape')
    await dialog.waitFor({state:'hidden'})
    assert.equal(count,0)
    await check(2)
    let previous=2
    for(const [i,hours] of edits.entries()){
      await page.setViewportSize(i===0?{width:320,height:844}:{width:1360,height:900})
      await page.emulateMedia({colorScheme:i===0?'dark':'light'})
      await edit(previous).click()
      assert.equal(await field.inputValue(),String(previous))
      await field.selectOption(String(hours))
      assert(await save.isEnabled())
      if(hours)await dialog.getByText(/使用中可能顺延/).waitFor()
      assert(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1&&d.getBoundingClientRect().bottom<=innerHeight+1))
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
      if(hours)await page.screenshot({path:folder+'-autostop-'+hours+'.png'})
      const response=page.waitForResponse(r=>r.url()===endpoint&&r.request().method()==='PUT')
      armed=true
      await save.click()
      assert.equal((await response).status(),204)
      await dialog.waitFor({state:'hidden'})
      await check(hours)
      await page.reload({waitUntil:'domcontentloaded'})
      await check(hours)
      assert.equal(count,i+1)
      previous=hours
      console.log('PASS unchanged stopped build, saved and reloaded TTL hours',hours)
    }
  }catch(err){
    if(page)await page.screenshot({path:folder+'-autostop-qa.png'}).catch(()=>{})
    throw err
  }finally{await browser.close()}
}
run().catch(err=>{console.log('Schedule check failed',err.name,err.stack?.match(/schedule\.cjs:(\d+)/)?.[1]);process.exitCode=1})
