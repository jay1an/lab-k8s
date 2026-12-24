// One designated QA account, one temporary grant, one short task. No workspace or admin writes.
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict')
const input = require('node:readline').createInterface({input:process.stdin})[Symbol.asyncIterator]()
const root = path.resolve(__dirname,'../../..')
const load = require('node:module').createRequire(root+'/target/sso-browser.VJsZ5H3b/package.json')
const {chromium} = load('playwright-core'), chrome = load('@sparticuz/chromium')
const host = 'https://coder.lab.apple1ab.site', base = host+'/lab/', api = host+'/api/v2/lab/platform'
const ddp = process.argv[2] === '--ddp'
const exchange = ddp || process.argv[2] === '--exchange'
const requestPath = 'requests/new?pool=gpu-standard&for=training&hours=2' + (ddp ? '&cards=2' : '')
const picker = exchange && require('../r71/picker.cjs')
const capacity = exchange || process.argv[2] === '--capacity'
const nested = capacity || process.argv[2] === '--project-input'
const folder = root+(ddp?'/target/r72':exchange?'/target/r71':capacity?'/target/r70':nested?'/target/r69':'/target/r68'), label = '新建 GPU 任务'
let step = 'initial'
const id = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/
const read = async () => JSON.parse((await input.next()).value)
const link = (page,name) => page.getByRole('link',{name,exact:true})
const button = (page,name) => page.getByRole('button',{name,exact:true})
const field = (page,name) => page.getByLabel(name,{exact:true})

async function accept() {
  process.umask(0o077)
  const {cookies,preview,project,proof,owner,why,allowance,request,pickerOnly} = await read()
  assert.equal(owner,'5453e237-fd55-41db-9610-4eb255ae3283')
  assert(/^r58-[0-9a-f]{10}$/.test(project) && /^[a-f0-9]{24}$/.test(proof))
  assert(!preview || fs.realpathSync(preview).startsWith(folder+'/'))
  const spec = {project, script:'train.py', args:['ok',proof], input:project+(nested?'/训练 样本':'-input'), cpu:1, memory_gib:2,
    minutes:5, requirements:true}
  if(exchange) Object.assign(spec,{project_source:'exchange', input_source:'exchange'})
  const encoded = Buffer.from(JSON.stringify(spec)).toString('base64url')
  const browser = await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
      FONTCONFIG_PATH:root+'/target/review-fonts'},
    args:['--disable-http2','--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  let requested = !!request, approved = !!allowance, submitted = false
  try {
    const ctx=await browser.newContext({serviceWorkers:'block', locale:'zh-CN', timezoneId:'Asia/Shanghai',
      reducedMotion:'reduce', colorScheme:'light', viewport:{width:1360,height:900}})
    ctx.setDefaultTimeout(14000)
    await ctx.addCookies(cookies)
    await ctx.route('**/*',route=>{
      const r=route.request(), u=new URL(r.url())
      if(u.origin!==host)return exchange ? picker.routeCloud(route,u) : route.abort()
      if(!['GET','HEAD'].includes(r.method())) {
        if(r.method()!=='POST')return route.abort()
        if(pickerOnly && u.pathname!=='/api/v2/authcheck')return route.abort()
        if(u.href===api+'/requests' && !requested && !approved) {
          assert.deepEqual(r.postDataJSON(), {pool:'gpu-standard',duration_seconds:3600,reason:why,
            gpu_tier:'standard',gpu_scope:'tier_extra',gpu_count:ddp ? 2 : 1})
          requested = true
        } else if(u.href===api+'/training/jobs' && approved && !submitted){
          assert.deepEqual(r.postDataJSON(),spec)
          submitted = true
        } else if(u.pathname!=='/api/v2/authcheck') return route.abort()
      }
      if(preview){
        if(r.resourceType()==='document'&&u.pathname.startsWith('/lab/'))return route.fulfill({path:path.join(preview,'index.html')})
        if(/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(u.pathname))return route.fulfill({path:path.join(preview,u.pathname.slice(5))})
      }
      return route.continue()
    })
    async function view(page,key) {
      for(const width of [320,390,1360]) {
        await page.setViewportSize({width,height:width>500?900:812})
        await page.waitForTimeout(120)
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
        await page.screenshot({path:path.join(folder,key+'-'+width+'.png'),fullPage:true})
      }
    }
    const form=await ctx.newPage()
    step='task prefill'
    await form.goto(base+'training/new'+(exchange?'':'#train='+encoded),{waitUntil:'domcontentloaded'})
    const projectField=field(form,'项目目录')
    assert.equal(await form.evaluate(async()=> (await (await fetch('/api/v2/users/me')).json()).id),owner)
    if(exchange) {
      step='Cloud project and input'
      await picker.choose({ctx,form,project,proof,view,spec})
      if(ddp){
        step='distributed selection'
        await field(form, '显卡型号').selectOption('tesla-t4-16gb')
        await button(form,'2 张').click()
        await field(form, '多卡启动方式').selectOption('torchrun')
        assert.equal(await button(form,'2 张').getAttribute('aria-pressed'),'true')
        await form.getByText(/PyTorch 2.7.1 · CUDA 12.8/).first().waitFor()
        await view(form,'ddp')
      }
      if(pickerOnly)return
    }
    if(await form.getByRole('group',{name:'显卡数量'}).count()){
      Object.assign(spec, {gpu_count: ddp ? 2 : 1, gpu_tier:'standard', environment:'pytorch-2.7.1-cu128',
                          launcher: ddp ? 'torchrun' : 'python'})
      if(ddp) spec.gpu_type_id='tesla-t4-16gb'
    }
    assert.equal(await projectField.inputValue(),project)
    if(nested && !exchange) {
      const origin = field(form,'数据目录位置'), relative = field(form,'只读数据目录')
      assert.equal(await origin.inputValue(),'project')
      assert.equal(await relative.inputValue(),'训练 样本')
      await origin.selectOption('home')
      assert.equal(await form.locator('#task-input-location bdi').textContent(),'~/训练 样本')
      await origin.selectOption('project')
      assert.equal(await form.locator('#task-input-location bdi').textContent(),'~/'+spec.input)
      console.log('PASS terminal prefill and project path selector')
    }
    let row = request
    if(!request) {
      step='request tab'
      const apply = link(form,ddp ? '申请额外 2 张 GPU' : '申请 GPU')
      assert.equal(await apply.getAttribute('href'),'/lab/'+requestPath)
      const [req]=await Promise.all([ctx.waitForEvent('page'),apply.click()])
      const hours=field(req,'授权时长（小时）')
      assert.equal(await hours.inputValue(),'2')
      assert(await req.evaluate(()=>!window.opener))
      assert.equal(await req.locator('#card-count').count(),0)
      await button(req,'1 小时').click()
      assert.equal(await hours.inputValue(),'1')
      await req.getByLabel(/申请用途/).fill(why)
      step='request saved'
      const [saved]=await Promise.all([req.waitForResponse(r=>r.url()===api+'/requests'&&r.request().method()==='POST'),
        button(req,'提交申请').click()])
      console.log('Request HTTP',saved.status())
      assert(saved.ok())
      row=(await saved.json()).id
      assert(id.test(row))
      console.log('REQUEST',row)
      await link(req,'查看申请').waitFor()
      await view(req,'pending')
      await link(req,'查看申请').click()
      await button(req,'刷新申请').waitFor()
      assert.equal(await link(req,label).count(),0)
      const duplicate=await ctx.newPage()
      await duplicate.goto(base+requestPath)
      await duplicate.getByText('该资源池已有待审批申请').waitFor()
      assert.equal(await button(duplicate,'提交申请').count(),0)
      assert.equal(await link(duplicate,'查看申请').getAttribute('href'),'/lab/requests/'+row)
      await duplicate.close()
      console.log('PASS pending request reopened without duplicate')
      console.log('READY',row)
      const approval=await read()
      assert.equal(approval.approved,row)
      approved=true
      step='approval detail'
      await button(req,'刷新申请').click()
      await link(req,label).waitFor()
      assert.equal(await link(req,label).getAttribute('href'),'/lab/training/new')
      await view(req,'approved')
      await req.close()
    }
    step='active grant'
    assert(approved && id.test(row))
    const grants=await ctx.newPage()
    await grants.goto(base+'grants')
    const current=grants.locator('.access-row').filter({has:link(grants,label)})
    await current.first().waitFor()
    assert.equal(await current.count(),1)
    assert.equal(await link(current,'查看申请').getAttribute('href'),'/lab/requests/'+row)
    await link(current,'创建工作区').waitFor()
    await view(grants,'grant')
    await link(current,label).click()
    await field(grants,'项目目录').waitFor()
    assert.equal(await field(grants,'项目目录').inputValue(),'')
    assert.equal(submitted,false)
    await grants.close()
    console.log('PASS approval and grants open a new task without allocating a GPU')
    step='original task after approval'
    await form.bringToFront()
    await button(form,'提交任务').waitFor({timeout:32000})
    assert.equal(await projectField.inputValue(),project)
    assert.equal(await field(form,'运行命令').inputValue(),(ddp ? '' : 'python ')+'train.py ok '+proof)
    assert.equal(await field(form,'只读数据目录').inputValue(),nested?'训练 样本':spec.input)
    if(nested)assert.equal(await field(form,'数据目录位置').inputValue(),'project')
    assert(await form.getByRole('checkbox',{name:/requirements/}).isChecked())
    assert.equal(await field(form,'最长运行时间（分钟）').inputValue(),'5')
    console.log('PASS ready with project, argument list, input, requirements and time retained')
    if(ddp){
      assert.equal(await field(form,'显卡型号').inputValue(),'tesla-t4-16gb')
      assert.equal(await button(form,'2 张').getAttribute('aria-pressed'),'true')
      assert.equal(await field(form,'多卡启动方式').inputValue(),'torchrun')
      await view(form,'ddp-approved')
    }
    step='submit once'
    const [created]=await Promise.all([form.waitForResponse(r=>r.url()===api+'/training/jobs'&&r.request().method()==='POST'),
      button(form,'提交任务').click()])
    console.log('Job HTTP',created.status())
    assert(created.ok() && submitted)
    const job=await created.json()
    assert(id.test(job.id))
    console.log('JOB',job.id)
    await form.waitForURL(base+'training/'+job.id)
  } finally {await browser.close()}
}
accept().then(()=>process.exit(0)).catch(e=>{
  console.error('FAIL',step,e.name,e.stack?.match(/request\.cjs:(\d+)/)?.[1]||'')
  process.exit(1)
})
