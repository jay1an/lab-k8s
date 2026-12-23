const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict')
const load = require('node:module').createRequire(process.cwd()+'/target/sso-browser.VJsZ5H3b/package.json')
const {chromium} = load('playwright-core'), chrome = load('@sparticuz/chromium')
const {cookies,preview,name,proof,mode,link,previous,queue}=JSON.parse(fs.readFileSync(0,'utf8'))
const host='https://coder.lab.apple1ab.site'
const jobs='/api/v2/lab/platform/training/jobs'
const output='target/r58/'

async function run(){
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),...(fs.existsSync('target/review-fonts/fonts.conf') ? {FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'} : {})},
    args:['--disable-http2','--host-resolver-rules=MAP coder.lab.apple1ab.site 192.168.1.206','--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  try {
    const ctx=await browser.newContext({serviceWorkers:'block',locale:'zh-CN',timezoneId:'Asia/Shanghai'})
    await ctx.addCookies(cookies)
    let submissions=0, created=''
    const release=queue&&require('../r64/queue.cjs')({host,name,queue,mode,preview})
    await ctx.route('**/*',route=>{
      const req=route.request(),u=new URL(req.url())
      if(u.origin!==host)return route.abort()
      if(!['GET','HEAD'].includes(req.method())){
        if(req.method()!=='POST'|| !mode)return route.abort()
        if(release && release.allowed(req,u,created))return route.continue()
        if(u.pathname===jobs){
          const spec=req.postDataJSON()
          assert.equal(spec.project,name)
          assert.equal(spec.input,name+'-input')
          assert.equal(spec.script,'train.py')
          assert.deepEqual(spec.args,[mode,proof])
          assert.equal(spec.requirements,true)
          assert.equal(spec.cpu,queue?2:1)
          assert.equal(spec.memory_gib,2)
          assert.equal(spec.minutes,5)
          assert.equal(++submissions,1)
        } else if(!created||mode!=='cancel'||u.pathname!==jobs+'/'+created+'/cancel') return route.abort()
      }
      if(preview) {
        if (req.resourceType()==='document' && u.pathname.startsWith('/lab/')) return route.fulfill({path:preview+'/index.html'})
        if(/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(u.pathname))return route.fulfill({path:path.join(preview,u.pathname.slice(5))})
      }
      return route.continue()
    })
    const page=await ctx.newPage(), failures=[]
    page.on('pageerror',err=>failures.push(err.name))
    page.setDefaultTimeout(13000)
    const capture=async key=>{
      for (const width of [390,1340]){
        await page.setViewportSize({width,height:860})
        await page.evaluate(()=>document.fonts.ready)
        await page.screenshot({path:output+key+'-'+width+'.png',fullPage:true,animations:'disabled'})
        const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)
        console.log(key,width,'overflow',overflow)
        assert(overflow<=1)
      }
    }
    if(link) {
      assert(link.startsWith(host+'/lab/training/new#train='))
      await page.goto(link)
      assert.equal(await page.getByLabel('项目目录',{exact:true}).inputValue(),name)
      assert.equal(await page.getByLabel('只读数据目录',{exact:true}).inputValue(),name+'-input')
      assert.equal(await page.getByLabel('运行命令',{exact:true}).inputValue(),'python train.py --epochs 20 --name "实验 A"')
      assert.equal(await page.getByLabel('最长运行时间（分钟）').inputValue(),'30')
      assert(await page.getByRole('checkbox',{name:/requirements/}).isChecked())
      assert.equal(submissions,0)
      console.log('PASS terminal prefill including UTF-8, no automatic submission')
    }
    await page.goto(host+'/lab/training')
    await page.getByRole('heading',{name:'GPU 任务',exact:true}).waitFor()
    await page.locator('.task-line[href]').first().waitFor()
    await capture('runs')
    await page.getByRole('link',{name:'新建任务'}).click()
    await page.getByLabel('项目目录',{exact:true}).fill(name)
    await page.getByLabel('只读数据目录',{exact:true}).fill(name+'-input')
    await page.getByLabel('运行命令',{exact:true}).fill(mode?'python train.py '+mode+' '+proof:'python train.py --epochs 20')
    await page.getByLabel('最长运行时间（分钟）').fill('5')
    await page.getByRole('checkbox',{name:/requirements/}).check()
    if(queue)await page.getByRole('spinbutton',{name:/CPU/}).fill('2')
    await capture('submit')
    if(mode){
      const response=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname===jobs)
      await page.getByRole('button',{name:'提交任务'}).click()
      const res=await response
      assert.equal(res.status(),201)
      const body=await res.json()
      created=body.id
      assert(/^[a-f0-9-]{36}$/.test(created))
      await page.waitForURL(host+'/lab/training/'+created)
      if(release)await release.stop(page,created)
      if(mode==='cancel'){
        await page.locator('pre').filter({hasText:'R58_TRAINED'}).waitFor({timeout:88000})
        await page.getByRole('button',{name:'取消任务'}).click()
        await page.getByRole('button',{name:'确认取消'}).click()
        await page.getByText('已取消',{exact:true}).waitFor({timeout:35000})
      }else{
        await page.getByText('已完成',{exact:true}).waitFor({timeout:95000})
        await page.locator('pre').filter({hasText:'R58_FINISHED'}).waitFor()
      }
      await page.getByRole('button',{name:'复制目录'}).waitFor()
      assert.equal(submissions,1)
    }else{
      await page.getByRole('link',{name:'取消',exact:true}).click()
      assert(/^[a-f0-9-]{36}$/.test(previous.id))
      const task=page.locator('.task-line[href="/lab/training/'+previous.id+'"]')
      const older=page.getByRole('button',{name:'加载更早的任务'})
      for(let n=0;n<4 && !await task.count() && await older.count();n++){
        const rows=page.locator('.task-line[href]')
        const seen=await rows.count()
        await older.click()
        await rows.nth(seen).waitFor()
      }
      await task.getByText(name,{exact:true}).click()
      await page.waitForURL(host+'/lab/training/'+previous.id)
      await page.getByRole('link',{name:'再次运行'}).waitFor()
    }
    await capture('result')
    await page.getByRole('link',{name:'再次运行'}).click()
    await page.getByLabel('项目目录',{exact:true}).waitFor()
    assert.equal(await page.getByLabel('项目目录',{exact:true}).inputValue(),name)
    if(!mode){
      assert.equal(new URL(page.url()).searchParams.get('from'),previous.id)
      assert.equal(await page.getByLabel('只读数据目录',{exact:true}).inputValue(),previous.spec.input)
      assert.equal(await page.getByLabel('最长运行时间（分钟）').inputValue(),String(previous.spec.minutes))
      assert.equal(await page.getByRole('checkbox',{name:/requirements/}).isChecked(),previous.spec.requirements)
      assert.equal(submissions,0)
    }
    assert.deepEqual(failures,[])
    console.log('PASS task list, form, result, rerun prefill',mode||'read only')
  } finally { await browser.close() }
}
run().catch(err=>{console.error(err.name,err.message.slice(0,165));process.exitCode=1})
