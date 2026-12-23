/* Only the controlled R44 identity and a fresh r59 workspace can submit a browser write. */
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict')
const tools=require('node:module').createRequire(process.cwd()+'/target/sso-browser.VJsZ5H3b/package.json')
const {chromium}=tools('playwright-core'), chrome=tools('@sparticuz/chromium')
const {preview,folder,cookies,action,name,owner,version,wid,parameters,image,watch,home,autoStop=0}=JSON.parse(fs.readFileSync(0,'utf8'))
const origin='https://coder.lab.apple1ab.site'
const base='/api/v2/'
const creating=action==='create'
const endpoint=creating?base+'users/'+owner+'/workspaces':base+'workspaces/'+wid+'/builds'

// Exercise Coder's own xterm. A rendered link or a connected agent alone
// doesn't demonstrate that the person can actually execute a shell command.
async function browserTerminal(ctx,terminal,clock){
  const target=new URL(await terminal.getAttribute('href'),origin)
  const parts=decodeURIComponent(target.pathname).split('/')
  assert.equal(target.origin,origin)
  assert(!target.search&&!target.hash&&!target.username&&!target.password)
  assert.equal(parts.length,4)
  assert.equal(parts[1],'@r44qaabf396')
  assert.equal(parts[2].split('.')[0],name)
  assert.equal(parts[3],'terminal')
  const [tab]=await Promise.all([ctx.waitForEvent('page',{timeout:12000}),terminal.click()])
  try {
    await tab.locator('[data-status="connected"]').waitFor({timeout:30000})
    const active=new URL(tab.url())
    assert.equal(active.origin,origin)
    assert.equal(decodeURIComponent(active.pathname),decodeURIComponent(target.pathname))
    const rows=tab.locator('div.xterm-rows')
    await rows.waitFor({timeout:10000})
    await rows.click()
    const suffix=require('node:crypto').randomBytes(6).toString('hex')
    await tab.keyboard.type("printf '%s%s\\n' LAB_PTY_ "+suffix)
    await tab.keyboard.press("Enter")
    // Separate literals prevent matching the echo of the command itself.
    await rows.getByText('LAB_PTY_'+suffix,{exact:true}).first().waitFor({timeout:12000})
    console.log('PASS click to interactive Coder shell with visible command output',Date.now()-clock,'ms')
    await tab.keyboard.type('exit')
    await tab.keyboard.press("Enter")
  } finally {await tab.close()}
}

async function run(){
  assert.equal(owner,'5453e237-fd55-41db-9610-4eb255ae3283')
  assert(/^r59-[a-f0-9]{10}$/.test(name)&&['create','stop','start'].includes(action))
  assert(creating?!wid:/^[a-f0-9-]{36}$/.test(wid))
  assert(!home||!creating)
  assert(autoStop===0||parameters.gpu_count==='1'&&[1,2,4,8].includes(autoStop))
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
      FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'},
    args:['--disable-http2','--host-resolver-rules=MAP coder.lab.apple1ab.site 192.168.1.206','--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  let page, sent=0, armed=false
  try {
    const ctx=await browser.newContext({serviceWorkers:'block',locale:'zh-CN',timezoneId:'Asia/Shanghai',
      viewport:{width:action==='stop'?390:1360,height:900},reducedMotion:'reduce',colorScheme:action==='stop'?'dark':'light'})
    await ctx.addCookies(cookies)
    await ctx.route('**/*',async route=>{
      const req=route.request(),u=new URL(req.url())
      if(u.origin!==origin)return route.abort()
      if(!['GET','HEAD'].includes(req.method())){
        if(req.method()!=='POST'||u.pathname!==endpoint||u.search||sent||!armed)return route.abort()
        try{
          const body=req.postDataJSON()
          if(creating){
            assert.equal(body.rich_parameter_values.length,Object.keys(parameters).length)
            assert.deepEqual(Object.fromEntries(body.rich_parameter_values.map(v=>[v.name,v.value])),parameters)
            assert.deepEqual(body,{name,template_version_id:version,rich_parameter_values:body.rich_parameter_values,
              ...(autoStop?{ttl_ms:autoStop*3600000}:{})})
          }else{
            assert.deepEqual(body,action==='start'?{transition:'start',template_version_id:version}:{transition:'stop'})
          }
          assert(!!req.headers()['x-csrf-token'])
        }catch(e){ console.log('Write guard rejected',action);return route.abort() }
        sent++
      }
      if(preview){
        if(req.resourceType()==='document'&&u.pathname.startsWith('/lab/'))return route.fulfill({path:path.join(preview,'index.html')})
        if(/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(u.pathname))return route.fulfill({path:path.join(preview,u.pathname.slice(5))})
      }
      return route.continue()
    })
    page=await ctx.newPage()
    page.setDefaultTimeout(18000)
    const failures=[]
    let watched='',events=0
    page.on('websocket',socket=>{
      const dest=new URL(socket.url())
      if(!dest.pathname.endsWith('/watch-ws'))return
      if(dest.origin!=='wss://coder.lab.apple1ab.site'||dest.search||dest.username||dest.password)failures.push('unexpected watch destination')
      watched=dest.pathname
      socket.on('framereceived',()=>events++)
    })
    page.on('pageerror',e=>failures.push(e.name))
    page.on('response',r=>{
      if(r.status()>=400 && r.url().startsWith(origin+base))console.log('HTTP',r.status(),r.request().method(),new URL(r.url()).pathname.split('/').pop())
      if(home && parameters.gpu_count==='1' && /\/me(\/usage)?$/.test(new URL(r.url()).pathname) && r.ok()){
        r.json().then(raw=>{
          const snapshot=raw.subject?raw.usage:raw
          if(snapshot?.usage && snapshot?.reserved)console.log('Observed GPU usage + reservations',
            snapshot.usage.gpu_standard,snapshot.reserved.gpu_standard)
        }).catch(()=>{})
      }
    })
    const route=creating?'/new'+(image?'?pool=cpu&personal_image_id='+image:''):'?selected='+wid
    await page.goto(home?origin+'/lab/':origin+'/lab/workspaces'+route,{waitUntil:'domcontentloaded'})
    const button=(node,label)=>node.getByRole('button',{name:label,exact:true})
    const row=page.locator(home?'article.desk-workspace':'article.workspace-card').filter({has:page.getByText(name,{exact:true})})
    let submit
    if(creating){
      if(parameters.gpu_count==='1'){
        await button(page,'GPU').click()
        await page.getByRole('option',{name:'GPU · PyTorch'}).waitFor({state:'attached'})
      }
      await page.getByLabel('工作区名称',{exact:true}).fill(name)
      const cpu=page.getByLabel('CPU（核）',{exact:true}),ram=page.getByLabel('内存（GiB）',{exact:true})
      assert.equal(await cpu.inputValue(),'1')
      assert.equal(await ram.inputValue(),'2')
      submit=button(page,'创建并启动')
      await cpu.fill('999')
      assert(await submit.isDisabled())
      await cpu.fill('1')
      const link=page.getByRole('link',{name:'在 Coder 中创建'})
      await link.waitFor()
      const handoff=new URL(await link.getAttribute('href'),origin)
      assert.equal(handoff.pathname,'/templates/'+(parameters.gpu_count==='1'?'lab-gpu-t4':'lab-cpu-small')+'/workspace')
      if(image)assert.equal(handoff.searchParams.get('param.personal_image_id'),image)
      else assert.equal(handoff.searchParams.get('param.environment'),parameters.environment)
      if(autoStop){
        const schedule=page.getByLabel('自动停止',{exact:true})
        assert.equal(await schedule.inputValue(),'0')
        await schedule.selectOption(String(autoStop))
        await link.waitFor({state:'hidden'})
        await page.screenshot({path:path.join(folder,name+'-schedule.png'),fullPage:true})
      }
    }else if(action==='stop'){
      if(autoStop)await row.getByText(/^预计停止 /).waitFor()
      await button(row,'停止').click()
      const dialog=page.getByRole('dialog')
      await dialog.waitFor()
      await page.keyboard.press('Escape')
      await dialog.waitFor({state:'hidden'})
      assert.equal(sent,0)
      await button(row,'停止').click()
      submit=button(dialog,'确认停止')
    }else{
      submit=button(row,'启动')
    }
    await submit.waitFor()
    assert.equal(sent,0)
    armed=true
    const clock=Date.now()
    const response=page.waitForResponse(r=>r.url()===origin+endpoint&&r.request().method()==='POST',{timeout:22000})
    await submit.click()
    const result=await response
    assert.equal(result.status(),201)
    const item=await result.json()
    const build=creating?item.latest_build:item
    assert.equal(build.workspace_owner_id,owner)
    assert.equal(build.workspace_name,name)
    assert.equal(build.template_version_id,version)
    assert.equal(sent,1)
    console.log('PASS',name,action,'HTTP 201, one write',Date.now()-clock,'ms')
    armed=false
    if(creating)await page.waitForURL(origin+'/lab/workspaces?selected='+item.id)
    if(action==='stop'){
      await row.getByText('已停止',{exact:true}).waitFor({timeout:135000})
      assert.equal(await row.getByText(/^预计停止 /).count(),0)
      assert.equal(await row.getByText('网页终端',{exact:true}).count(),0)
      console.log('PASS browser stopped',Date.now()-clock,'ms')
    }else{
      await row.getByText('运行中',{exact:true}).waitFor({timeout:180000})
      await row.getByText('网页终端',{exact:true}).waitFor({timeout:38000})
      if(autoStop)await row.getByText(/^预计停止 /).waitFor()
      const terminal=home?row.getByRole('link',{name:'网页终端',exact:true}):
        row.locator('li').filter({hasText:'网页终端'}).getByRole('link',{name:'打开',exact:true})
      await terminal.waitFor({timeout:18000})
      assert.equal(new URL(await terminal.getAttribute('href')).origin,origin)
      await button(row,'复制 SSH 命令').waitFor()
      console.log('PASS browser running, web terminal link and SSH',Date.now()-clock,'ms')
      await browserTerminal(ctx,terminal,clock)
    }
    if(watch){
      console.log('Workspace notifications received',events)
      assert.equal(watched,'/api/v2/workspaces/'+build.workspace_id+'/watch-ws')
      assert(events>0)
    }
    if(home&&parameters.gpu_count==='1'){
      const running=action==='start'
      const remaining=running?'0':'1'
      const used=running?'1':'0'
      const mine=page.locator('.desk-availability a').filter({hasText:'个人可用'}).locator('strong')
      const budget=page.locator('.desk-meter').filter({hasText:'标准 GPU'}).locator('dd strong')
      await mine.filter({hasText:new RegExp('^'+remaining+'$')}).waitFor({timeout:14000})
      await budget.filter({hasText:new RegExp('^'+used+' 张$')}).waitFor({timeout:14000})
      console.log('PASS refreshed GPU balance',remaining,'available',used,'used')
    }
    assert.equal(sent,1)
    assert.deepEqual(failures,[])
    await page.screenshot({path:path.join(folder,name+'-'+action+'.png'),fullPage:true})
  } catch(e) {
    if(page){
      console.log('Browser state',await page.evaluate(()=>Array.from(document.querySelectorAll('main .alert,main .danger-text,.error-title,.workspace-badges,.ws-review')).map(n=>n.innerText.slice(0,96)).slice(0,6)))
      await page.screenshot({path:path.join(folder,name+'-error.png'),fullPage:true})
    }
    throw e
  } finally{ await browser.close() }
}
run().catch(e=>{console.error(e.name,e.message.split('\n')[0].slice(0,116));process.exitCode=1})
