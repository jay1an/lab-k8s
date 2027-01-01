const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict')
const { chromium, chrome } = require('../local/browser/launch.cjs').browserTools()
const {cookies,preview,user,folder,pages,widths,strict,dark,viewport,no_screens,scale,example_revision,verification_user} = JSON.parse(fs.readFileSync(0,'utf8'))
const host='https://coder.lab.apple1ab.site'
const student={home:'',work:'workspaces',new:'workspaces/new',env:'environments',resources:'resources',storage:'storage',
  requests:'requests',apply:'requests/new?pool=gpu-standard',grants:'grants',guide:'guide',image:'environments/request'}
const member={training:'training',submit:'training/new'}
const admin={approvals:'admin/approvals',users:'admin/users',access:'admin/grants',audit:'admin/audit',versions:'admin/environments',review:'admin/image-requests'}
const routes={...student,...(user==='admin'? admin:member)}
const distributed = require('../r72/portal.cjs')
const storage = require('./storage.cjs')
if (user === 'qa' && pages?.includes('credits')) routes.credits = ''
if (user === 'admin' && pages?.includes('templates')) routes.templates = 'admin/users'
if (user === 'admin' && pages?.includes('gpuusage')) routes.gpuusage = 'admin/gpu'
if (user === 'qa' && pages?.includes('components')) routes.components = 'environments'
if (user === 'qa' && pages?.includes('backup')) routes.backup = 'storage'
if (user==='admin' && pages?.includes('members')) routes.members='admin/users'
if (user==='admin' && pages?.includes('studentaccess')) routes.studentaccess='admin/users'
if(user==='qa')distributed.register(routes,pages,example_revision)
if(user==='qa'&&pages?.includes('organize'))routes.organize='training'
if(user==='qa'&&pages?.includes('jobflow'))routes.jobflow='training'
if(user==='qa'&&pages?.includes('draft'))routes.draft='training/new'
if(user==='qa'&&pages?.includes('setupreturn'))routes.setupreturn='workspaces/new?pool=gpu-standard'
if(user==='qa'&&pages?.includes('example'))routes.example='guide?topic=training'
if(user==='qa'&&pages?.includes('download'))routes.download='guide?topic=download'
if(user==='qa'&&pages?.includes('completion')){
  const {last,tasks}=JSON.parse(fs.readFileSync('target/r71/trial.json','utf8'))
  assert(/^[a-f0-9-]{36}$/.test(last)&&tasks[last]==='ok')
  routes.completion='training/'+last
}
if(user==='qa'&&pages?.includes('nested'))routes.nested='training/new'
if(user==='qa'&&pages?.includes('taskchoose'))routes.taskchoose='requests/new'
if(user==='qa'&&pages?.includes('taskapply'))routes.taskapply='requests/new?pool=gpu-standard&for=training&minutes=125&cards=2'
if(user==='qa'&&pages?.includes('taskpast')){
  const closed=JSON.parse(fs.readFileSync('target/r68/trial.json','utf8'))
  assert(closed.deleted&&closed.clean&&closed.revoked&&/^[a-f0-9-]{36}$/.test(closed.request))
  routes.taskpast='requests/'+closed.request
}
if(pages?.includes('disk'))routes.disk='storage'
const native={coder:'/workspaces',cpu:'/templates/lab-cpu-small/workspace',gpu:'/templates/lab-gpu-t4/workspace'}
async function run(){
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
      ...(fs.existsSync('target/review-fonts/fonts.conf') ? {FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'} : {})},
    args:['--disable-http2','--host-resolver-rules=MAP coder.lab.apple1ab.site 192.168.1.206','--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  try{
    const ctx=await browser.newContext({serviceWorkers:'block',deviceScaleFactor:scale||1,locale:'zh-CN',timezoneId:'Asia/Shanghai',
      reducedMotion:'reduce',colorScheme:dark?'dark':'light'})
    await ctx.addCookies(cookies)
    const failures=[]
    await ctx.route('**/*',route=>{
      const req=route.request(),u=new URL(req.url())
      if(u.origin!==host)return route.abort()
      if(!['GET','HEAD'].includes(req.method()) && !(u.pathname==='/api/v2/authcheck'&&req.method()==='POST'))return route.abort()
      if(preview){
        if(req.resourceType()==='document'&&u.pathname.startsWith('/lab/'))return route.fulfill({path:path.join(preview,'index.html')})
        if(/^\/lab\/assets\/[\w-]+\.(js|css|woff2|svg)$/.test(u.pathname))return route.fulfill({path:path.join(preview,u.pathname.slice(5))})
      }
      return route.continue()
    })
    const page=await ctx.newPage()
    page.on('pageerror',err=>failures.push(err.name))
    page.on('response',res=>{
      if(res.status()>=400&&new URL(res.url()).pathname.startsWith('/api/v2/lab/platform/'))failures.push('API '+res.status())
    })
    page.setDefaultTimeout(14000)
    for(const key of pages||Object.keys(routes)){
      assert(Object.hasOwn(routes,key)||Object.hasOwn(native,key)||['open','confirm','schedule','gpuform','catalog','device','grantfilters','requestdetail','adjust','cpurequest','useredit','history','grantadmin','register'].includes(key))
      const upstream=Object.hasOwn(native,key)
      const uri=host+(upstream?native[key]:'/lab/'+(routes[key]??({schedule:'workspaces',register:'admin/environments',grantadmin:'admin/grants',history:'admin/audit',useredit:'admin/users',cpurequest:'requests/new?pool=cpu',adjust:'requests/new',grantfilters:'grants',requestdetail:'requests',device:'resources',catalog:'environments',confirm:'workspaces',open:'workspaces',gpuform:'workspaces/new?pool=gpu-standard'})[key]))
      for(const width of widths) {
        const height=width<=500?844:928
        await page.setViewportSize({width,height})
        const sample=['disk','grantadmin'].includes(key)&&page.waitForResponse(r=>r.url()===host+'/api/v2/lab/platform/me'&&r.ok())
        const catalog=['register','versions'].includes(key)&&page.waitForResponse(
          r=>r.url()===host+'/api/v2/lab/platform/admin/environments'&&r.ok())
        await page.goto(uri,{waitUntil:'domcontentloaded'})
        if(!upstream)await page.locator('main h1').first().waitFor()
        await page.waitForLoadState('networkidle',{timeout:5200}).catch(()=>{})
        if(!upstream) {
          const title=await page.locator('main h1').first().innerText()
          if(!title.trim()||/不存在|无权|权限不足|无法访问|访问受限|加载失败/.test(title))failures.push(key+' route unavailable')
          if (key === 'gpuusage') await require('./gpu-overview.cjs')(page, verification_user)
          if (key === 'credits') {
            await page.getByRole('button', {name:'用量明细'}).click()
            const dialog = page.getByRole('dialog')
            // Monthly controls and pagination share styling. Check the
            // controls independently on both short and long statements.
            const control = name => dialog.getByRole('button', { name, exact: true })
            await control('上月').waitFor()
            await control('下月').waitFor()
            assert.equal(await control('本月追加').count(), 0)
            if (await control('下一页').count()) {
              assert(await control('上一页').isDisabled())
              await control('下一页').click()
              await dialog.getByText(/^第 2 页 · 共 \d+ 条$/).waitFor()
              await control('上一页').click()
              await dialog.getByText(/^第 1 页 · 共 \d+ 条$/).waitFor()
              console.log('PASS personal GPU statement pages 1, 2, 1')
            }
          }
          if (key === 'templates') {
            assert.equal(await page.getByLabel('按等级筛选').count(), 0)
            await page.getByRole('button', {name:'资源模板', exact:true}).click()
            await page.getByRole('button', {name:'新建模板'}).click()
            await page.getByLabel(/每月 GPU 积分/).waitFor()
          }
          if(key==='members')await require('../r77/form.cjs')(page)
          if(key==='studentaccess')await require('../r79/readback.cjs')(page)
          if(key==='ddpform')await distributed.configure(page)
          if(key==='ddpresult')await distributed.checkResult(page)
          if(key==='home'){
            assert.equal(title,'总览')
            await page.locator('main .desk-grid').waitFor()
          }
          if(key==='storage')await page.locator('main .disk-backup').waitFor()
          if(key==='completion'){
            // A separate read-only session observes the QA task. Its original
            // client must keep measuring card use and clean up independently.
            const active=page.locator('.task-activity')
            await active.waitFor()
            assert.match(await page.title(),/^GPU /)
            await page.getByRole('link',{name:'环境与镜像',exact:true}).click()
            await page.waitForURL(host+'/lab/environments')
            await active.waitFor()
            const notice=page.locator('.task-finished')
            await notice.waitFor({timeout:90000})
            assert.match(await notice.innerText(),/GPU 任务已完成/)
            assert.equal(await active.count(),0)
            // Keep the completion cue in a background tab until acknowledged.
            assert.match(await page.title(),/^GPU 已完成 · 环境与镜像/)
            await notice.getByRole('link',{name:'查看结果'}).click()
            await page.waitForURL(uri)
            await notice.waitFor({state:'hidden'})
            await page.waitForFunction(()=>document.title.startsWith('GPU 任务 · '))
            console.log('PASS sidebar, title, background completion and return to same result')
          }
          if(key==='draft')await require('../r71/draft.cjs')(page)
          if(key==='setupreturn')await require('../r71/setup_return.cjs')(page)
          if(key==='nested'){
            const input=page.getByLabel('只读数据目录',{exact:true})
            const from=page.getByLabel('数据目录位置',{exact:true})
            const project=page.getByLabel('项目目录',{exact:true})
            const hint=page.locator('#task-input-location')
            assert.equal(await from.inputValue(),'home')
            await project.fill('projects/resnet')
            await input.fill('samples/train')
            assert.equal(await hint.locator('bdi').textContent(),'~/samples/train')
            await from.selectOption('project')
            assert.equal(await hint.locator('bdi').textContent(),'~/projects/resnet/samples/train')
            await input.fill('实验数据/'+'datafolder'.repeat(9))
            assert(await hint.evaluate(el=>el.scrollWidth<=el.clientWidth+1))
            await input.fill('data/train')
            await page.getByLabel('运行命令',{exact:true}).fill('python train.py --epochs 10')
            await page.getByRole('checkbox',{name:/requirements/}).check()
            assert.equal(await hint.locator('bdi').textContent(),'~/projects/resnet/data/train')
            await page.getByRole('heading',{name:'运行项目'}).click()
          }
          if(key==='taskpast'){
            await page.getByText('已批准',{exact:true}).waitFor()
            await page.getByText('已撤销',{exact:true}).waitFor()
            assert.equal(await page.getByRole('link',{name:'新建 GPU 任务',exact:true}).count(),0)
          }
          if(key==='taskchoose')await require('../r71/requests.cjs')(page)
          if(key==='taskapply'){
            assert.equal(title,'申请 GPU 任务额度')
            await page.getByRole('heading',{name:/· 2 张$/}).waitFor()
            const minutes=page.getByLabel('运行时长（分钟）')
            assert.equal(await minutes.inputValue(),'125')
            await page.getByText('本次训练共 2 张 GPU · 2 小时 5 分钟',{exact:true}).waitFor()
            assert.equal(await page.getByText(/额外 2 张/).count(),0)
            assert.equal(await page.getByLabel('整卡数量').count(),0)
            assert.equal(await page.getByLabel('工作区类型').count(),0)
            await page.getByRole('button',{name:'4 小时',exact:true}).click()
            assert.equal(await minutes.inputValue(),'240')
            await page.getByRole('button',{name:'2 小时',exact:true}).click()
            assert.equal(await minutes.inputValue(),'120')
          }
        }
        if (key==='disk') await storage.measurement(page, await sample)
        if (key === 'backup') await storage.backup(page, host)
        if(key==='schedule'){
          assert.equal(user,'b')
          const row=page.locator('.workspace-card').filter({hasText:/T4/}).filter({hasText:'已停止'}).first()
          await row.getByRole('button',{name:'查看连接方式',exact:true}).click()
          const edit=row.getByRole('button',{name:/^修改自动停止时间/})
          await edit.click()
          const dialog=page.getByRole('dialog',{name:'修改自动停止时间'})
          const field=dialog.getByRole('combobox',{name:'自动停止'})
          const original=await field.inputValue()
          await field.selectOption(original==='2'?'4':'2')
          await dialog.getByText(/使用中可能顺延/).waitFor()
          assert(await dialog.getByRole('button',{name:'保存'}).isEnabled())
          assert(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1&&d.getBoundingClientRect().bottom<=innerHeight))
          if(!no_screens)await page.screenshot({path:path.join(folder,'ttl-'+width+'.png')})
          await page.keyboard.press('Escape')
          await dialog.waitFor({state:'hidden'})
          await edit.click()
          assert.equal(await field.inputValue(),original)
          await dialog.getByRole('button',{name:'取消'}).click()
          console.log('PASS old GPU template and abandoned edit unchanged')
        }
        if(key==='organize')await require('./organize.cjs')(page)
        if(key==='jobflow')await require('../r64/taskflow.cjs').flow(page,{folder:no_screens?null:folder,width,dark})
        if(key==='grantfilters'||key==='requestdetail'){
          assert.equal(user,'b')
          const rows=page.locator('.activity-list article')
          assert.equal(await rows.count(),4)
          const filter=async(name,count)=>{
            const btn=page.getByRole('button',{name,exact:true})
            await btn.click()
            await page.locator('section.activity-list').waitFor()
            assert.equal(await btn.getAttribute('aria-pressed'),'true')
            assert.equal(await rows.count(),count)
            for(const pill of await rows.locator('.pill').allTextContents())assert.equal(pill,name)
          }
          if(key==='grantfilters'){
            await filter('生效中',0)
            await filter('已撤销',1)
            await filter('已过期',3)
            await rows.first().getByRole('link',{name:'查看申请'}).click()
          }else{
            await filter('待审批',0)
            await filter('已批准',4)
            await rows.first().getByRole('link').click()
          }
          await page.getByRole('heading',{name:'申请详情',exact:true}).waitFor()
          await page.getByRole('heading',{name:'临时授权',exact:true}).waitFor()
          assert.deepEqual(await page.locator('.activity-detail .pill').allTextContents(),['已批准','已过期'])
          assert.equal(await page.getByRole('button',{name:'撤回申请'}).count(),0)
          assert.equal(await page.locator('.activity-detail details[open]').count(),0)
          console.log('PASS '+key+' historical approval and expired grant')
        }
        if(key==='adjust'){
          const quantity=page.getByLabel('整卡数量')
          await quantity.waitFor()
          assert.equal(await quantity.inputValue(),'1')
          await page.getByRole('button',{name:'增加一张'}).click()
          assert.equal(await quantity.inputValue(),'2')
          await page.getByRole('button',{name:'12 小时',exact:true}).click()
          await page.locator('form footer').getByText('额外 2 张 · 12 小时').waitFor()
          assert.equal(await page.getByRole('button',{name:'提交申请'}).count(),1)
        }
        if(key==='cpurequest'){
          await page.getByText('CPU 池无需审批').waitFor()
          assert.equal(await page.getByRole('button',{name:'提交申请'}).count(),0)
          assert.equal(await page.getByRole('link',{name:'创建工作区',exact:true}).getAttribute('href'),'/lab/workspaces/new?pool=cpu')
        }
        if(key==='example') await require('../r71/guide.cjs')(page,example_revision)
        if(key==='download') await require('../r75/download.cjs')(page)
        if(key==='guide') {
          await page.getByText('第一次使用工作区',{exact:true}).waitFor()
          const help=page.locator('main .help')
          assert.equal(await help.locator('details[open]').count(),1)
          await help.getByText('在网盘和工作区之间传文件',{exact:true}).click()
          if(user!=='admin'){
            await help.getByText('/exchange',{exact:true}).waitFor()
            await help.getByText('让 GPU 在后台跑训练',{exact:true}).click()
            const workspace=help.getByRole('button',{name:'从工作区提交'})
            if(await workspace.count())await workspace.click()
            await help.getByText('lab train python train.py --epochs 20',{exact:true}).waitFor()
            assert.equal(await help.getByText('/datasets',{exact:true}).count(),user==='qa'?0:1)
          }else{
            assert.equal(await help.getByText('/exchange',{exact:true}).count(),0)
            assert.equal(await help.getByText('让 GPU 在后台跑训练',{exact:true}).count(),0)
          }
          assert.equal(await help.getByRole('link',{name:/论文/}).count(),0)
        }
        if(key==='useredit') {
          assert.equal(user,'admin')
          const members=page.locator('.member-row')
          assert((await members.count())>=6)
          await page.getByLabel('按账号状态筛选').selectOption('suspended')
          await page.locator('.member-row').first().waitFor()
          assert((await members.locator('.pill').allTextContents()).every(x=>x==='停用'||x==='已毕业'||x==='停用中'))
          await page.getByLabel('按账号状态筛选').selectOption('active')
          await page.getByLabel('搜索姓名或用户名').fill('r44qaabf396')
          await page.getByRole('button',{name:'搜索',exact:true}).click()
          await page.waitForFunction(()=>document.querySelectorAll('.member-row').length===1 && document.querySelector('.member-name b')?.textContent==='r44qaabf396')
          // Use the current quota of the exact test account. Resizing its
          // volume must not turn a correct read-only form into a failed check.
          const target=new URL(await members.first().getAttribute('href'),host)
          assert.equal(target.origin,host)
          const match=target.pathname.match(/^\/lab\/admin\/users\/([a-f0-9-]{36})$/)
          assert(match,'expected account details link')
          const id=match[1]
          const [response]=await Promise.all([
            page.waitForResponse(r=>r.url()===host+'/api/v2/lab/platform/admin/users/'+id && r.ok()),
            members.first().click(),
          ])
          const {subject,limits}=await response.json()
          assert.equal(subject.coder_user_id,id)
          assert.equal(subject.username,'r44qaabf396')
          assert.equal(subject.is_admin,false)
          assert(Number.isSafeInteger(limits.home_bytes) && limits.home_bytes>0)
          await page.getByRole('button',{name:'保存额度',exact:true}).waitFor()
          assert.equal(await page.getByLabel(/个人磁盘容量/).inputValue(),String(limits.home_bytes/2**30))
          console.log('PASS account state, search and limits without changing settings')
        }
        if(key==='register'||key==='versions'){
          assert.equal(user,'admin')
          const rows=page.locator('.environment-release')
          await rows.first().waitFor()
          assert.equal(await rows.count(),3)
          // Releases accumulate over time. Verify every version within its
          // own environment, including the collapsed historical versions.
          const {items}=await (await catalog).json()
          assert.equal(items.length,3)
          for(const [index,environment] of items.entries()){
            const row=rows.nth(index)
            assert.equal(await row.locator('h2').innerText(),environment.name)
            const labels=await row.locator('.release > summary > strong').allTextContents()
            assert.deepEqual(labels.sort(),environment.versions.map(v=>v.version_label).sort())
            assert.equal(await row.getByText('当前可创建',{exact:true}).count(),1)
          }
          if(key==='register'){
            await page.getByRole('button',{name:'新建环境'}).click()
            const dialog=page.getByRole('dialog')
            await dialog.getByLabel('环境名称').pressSequentially('r59')
            assert.equal(await dialog.getByLabel('环境名称').inputValue(),'r59')
            await dialog.getByLabel('环境 ID').fill('cpu-dev-diagnostics-r26')
            await dialog.getByText('这个环境 ID 已被使用',{exact:true}).waitFor()
            await page.keyboard.press('Escape')
            for(const index of [0,2]){
              const row=rows.nth(index)
              const version=row.locator('.release').first()
              await version.locator('summary').click()
              const info=await version.locator('.audit-info > div').filter({has:page.getByText('模板版本',{exact:true})}).locator('dd').innerText()
              await version.getByRole('button',{name:'弃用',exact:true}).click()
              await dialog.getByText('当前创建入口正在使用这个版本').waitFor()
              assert(await dialog.getByRole('button',{name:'确认弃用'}).isDisabled())
              await dialog.getByRole('button',{name:'取消'}).click()
              await version.locator('summary').click()
              await row.getByRole('button',{name:'登记新版本'}).click()
              await dialog.getByLabel('Coder 模板版本 ID').fill(info)
              await dialog.getByRole('button',{name:'核对模板'}).click()
              await dialog.getByText(/当前模板版本/).waitFor()
              assert.equal(await dialog.getByLabel('环境参数').inputValue(),index?'gpu-t4-pytorch-r33':'cpu-dev-diagnostics-r26')
              assert.equal(await dialog.getByLabel('最多使用显卡').inputValue(),index?'2':'0')
              assert(await dialog.getByRole('button',{name:'登记版本',exact:true}).isDisabled())
              if(index)assert.equal(await dialog.getByLabel('显卡型号').inputValue(),'tesla-t4-16gb')
              else await dialog.getByRole('button',{name:'取消'}).click()
            }
            assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1))
            console.log('PASS duplicate environment, cancel deprecation, CPU and GPU template prefill, no writes')
          }
        }
        if(key==='history'){
          const rows=page.locator('.audit-events details')
          await rows.first().waitFor()
          const first=await rows.first().locator('time').getAttribute('datetime')
          const ids=await rows.locator('dd:last-child').allTextContents()
          assert.equal(await rows.count(),16)
          await page.getByRole('button',{name:'下一页'}).click()
          await rows.first().waitFor()
          await page.getByText('第 2 页',{exact:true}).waitFor()
          assert(!(await rows.locator('dl > div:last-child dd').allTextContents()).some(id=>ids.includes(id)))
          await page.getByRole('button',{name:'上一页'}).click()
          await rows.first().waitFor()
          assert.equal(await rows.first().locator('time').getAttribute('datetime'),first)
          await page.getByLabel('按动作筛选').selectOption('training.succeeded')
          await rows.first().waitFor()
          const event=await rows.first().locator('time').getAttribute('datetime')
          const day=new Date(Date.parse(event)+8*3600000).toISOString().slice(0,10)
          await page.getByLabel('按日期筛选（北京时间）').fill(day)
          await rows.first().waitFor()
          const selected=await rows.locator('summary strong').allTextContents()
          assert(selected.length>0&&selected.every(x=>x==='GPU 任务 · 已完成'))
          assert((await rows.locator('time').allTextContents()).every(x=>x.startsWith(day.replaceAll('-','/'))))
          await rows.first().locator('summary').click()
          await rows.first().getByText('事件编号',{exact:true}).waitFor()
          console.log('PASS audit paging, date and GPU completion filter')
        }
        if(key==='grantadmin')await require('./grants.cjs').checkAdminGrants(page, await sample)
        if(key==='device') {
          const cards=page.locator('.machine-list article')
          assert.equal(await cards.count(),4)
          const other=page.locator('.machine-others')
          if(user==='admin'){
            assert.equal(await other.count(),0)
          }else{
            assert.equal(await page.locator('.machine-list article:visible').count(),2)
            await other.locator(':scope > summary').click()
            assert.equal(await page.locator('.machine-list article:visible').count(),4)
          }
          await page.getByRole('button',{name:'筛选',exact:true}).click()
          await page.getByLabel('搜索节点名称').fill('lab-control')
          assert.equal(await page.locator('.machine-list article:visible').count(),2)
          await page.getByLabel('搜索节点名称').fill('')
          await page.getByLabel('角色',{exact:true}).selectOption('compute')
          await page.getByLabel('GPU 型号',{exact:true}).selectOption({index:1})
          assert.equal(await cards.count(),2)
          await page.getByRole('button',{name:'展开逐卡详情'}).first().click()
          assert.equal(await page.locator('.machine-device').count(),2)
          assert.equal(await page.getByRole('progressbar',{name:'GPU 余量'}).count(),1)
        }
        if(key==='components') await require('./components.cjs')(page, uri)
        if(key==='catalog') {
          const rows=page.locator('.env-row')
          assert.equal(await rows.count(),3)
          for(const row of await rows.all()){
            const open=row.getByRole('link',{name:/创建工作区/})
            const launch=new URL(await open.getAttribute('href'),host)
            const history=new URL(await row.getByRole('link',{name:/版本记录/}).getAttribute('href'),host)
            assert.equal(launch.origin,host)
            assert.equal(history.origin,host)
            const template=launch.searchParams.get('template'), environment=launch.searchParams.get('environment')
            assert(template&&environment&&launch.searchParams.get('revision'))
            await open.click()
            await page.waitForFunction(([template,env])=>document.querySelector('select[aria-label="基础环境"]')?.value===JSON.stringify([template,env]),[template,environment])
            await page.goto(history.href)
            await page.getByText('当前版本',{exact:true}).waitFor()
            assert.equal(new URL(await page.getByRole('link',{name:'创建工作区',exact:true}).getAttribute('href'),host).href,launch.href)
            await page.getByRole('link',{name:'申请升级',exact:true}).click()
            const preset=page.getByRole('combobox',{name:/参考基础环境/})
            await preset.waitFor()
            assert.equal(await preset.inputValue(),history.pathname.split('/').at(-1))
            await page.goto(uri)
            await rows.nth(2).waitFor()
          }
          if(user==='qa'){
            await page.getByRole('button',{name:'撤销',exact:true}).click()
            const confirm=page.getByRole('dialog',{name:'撤销个人镜像'})
            await confirm.getByRole('button',{name:'返回',exact:true}).click()
            await confirm.waitFor({state:'detached'})
          }
          console.log('PASS three official choices and current versions, no writes')
        }
        if(['open','confirm'].includes(key)) {
          const row=page.locator('.workspace-card').first()
          await row.getByRole('button',{name:key==='confirm'?(user==='a'?'停止':'更新并启动'):'查看连接方式',exact:true}).click()
          if(key==='confirm')await page.getByRole('dialog').waitFor()
          else await row.locator('.ws-trace').waitFor()
          await page.waitForLoadState('networkidle',{timeout:3000}).catch(()=>{})
        }
        await page.evaluate(()=>document.fonts.ready)
        const metrics=await page.evaluate(()=>{
          const width=document.documentElement.scrollWidth-innerWidth
          const h=document.documentElement.scrollHeight
          const main=document.querySelector('main')||document.body
          const overflow=Array.from(main.querySelectorAll('button,a,h1,h2,p,dt,dd,.btn'))
            .filter(el=>el.clientWidth>0 && el.scrollWidth>el.clientWidth+2 && getComputedStyle(el).overflowX==='visible')
            .map(el=>el.tagName+'.'+el.className).slice(0,4)
          return [width,h,main.innerText.length,overflow]
        })
        console.log(user,key,width,'overflow',metrics[0],'height',metrics[1],'chars',metrics[2],metrics[3].join(','))
        if(!no_screens)await page.screenshot({path:path.join(folder,key+'-'+width+'.png'),fullPage:!viewport,animations:'disabled'})
        if(!upstream&&metrics[0]>1)failures.push(key+' page overflow '+width)
        if(key==='ddpresult')await distributed.replay(page)
        if(key==='home'&&width<=500) {
          await page.getByRole('button',{name:'打开导航'}).click()
          const drawer=page.getByRole('dialog',{name:'导航'})
          await drawer.waitFor()
          if(!no_screens)await page.screenshot({path:path.join(folder,'drawer-'+width+'.png'),animations:'disabled'})
          assert.equal(await drawer.getByRole('link',{name:'GPU 任务'}).count(),user==='admin'?0:1)
          await page.keyboard.press('Escape')
          await drawer.waitFor({state:'hidden'})
        }
      }
    }
    if(failures.length)console.log('Issues',JSON.stringify(failures))
    if(strict)assert.deepEqual(failures,[])
  }finally{await browser.close()}
}
run().catch(err=>{console.error(err.name,err.message.slice(0,140));process.exitCode=1})
