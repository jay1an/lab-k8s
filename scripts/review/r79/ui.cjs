/** Build verification using local assets and synthetic members. No external requests. */
const fs = require('node:fs')
const path = require('node:path')
const crypto = require('node:crypto')
const assert = require('node:assert/strict')
const { launchPreview, checkChinese } = require('../local/browser/launch.cjs')
const [dist='target/r79-review/dist', out='target/r79-review/screens'] = process.argv.slice(2)
fs.mkdirSync(out, { recursive: true, mode: 0o700 })
const base = 'https://coder.lab.apple1ab.site'
const prefix = '/api/v2/lab/platform'
const fixture = name => JSON.parse(fs.readFileSync('web/lab-portal/src/fixtures/'+name+'.json'))
const profiles = [
  { key:'starter',cores:2,memory_gib:8,home_gib:20,workspaces:1 },
  { key:'research',cores:4,memory_gib:16,home_gib:50,workspaces:2 },
]

async function verify(browser, width, scheme) {
  const context = await browser.newContext({
    reducedMotion:'reduce', serviceWorkers:'block', locale:'zh-CN', colorScheme:scheme,
    viewport:{width, height:width<600 ? 740 : 880},
  })
  const page = await context.newPage()
  page.setDefaultTimeout(5000)
  const errors = []
  page.on('pageerror', e => errors.push(e.name))
  const admin = fixture('me/me-admin')
  const user = fixture('r13-observed-state').admin_users.find(row=>row.subject.username==='r8-member')
  Object.assign(user.subject,{username:'lin-xy',display_name:'林晓雨',academic_role:'student'})
  Object.assign(user.subject, {status:'active', tier:'gpu', is_admin:false})
  // A queued training job implies a member with an initialized home.
  user.home.status='READY'
  user.home.quota={configured:true,hard_limit_bytes:100*2**30,enforce:'longhorn'}
  const items = [{username:'lin-xy',display_name:'林晓雨',role:'student',profile:'research',
    request_id:crypto.randomUUID(),coder_user_id:user.subject.coder_user_id,stage:'linked'}]
  const advisors = [
    { key:'b'.repeat(64), username:'chen', display_name:'陈平' },
    { key:'c'.repeat(64), username:'zhou', display_name:'周文' },
  ]
  const selected = [advisors[0].key]
  const active = {
    id:items[0].request_id, username:items[0].username, coder_user_id:user.subject.coder_user_id,
    revision:1, stage:'ready', busy:true, storage_busy:false, compute:true,
    activity:{workspace:false,training:'queued',gpu_held:false},
    settings:{gpus:1, projects:true, exchange:true, advisors:selected},
    observed:{training:true, projects:true, exchange:true, advisors:selected},
  }
  const catalog = JSON.parse(fs.readFileSync('services/lab-policy/internal/model/student_access.json'))
  const services={catalog,advisors_available:true,advisors,students:[active]}
  const changes=[]
  const keys = new Set()
  const detail = '/admin/users/'+user.subject.coder_user_id
  const password = crypto.randomBytes(10).toString('hex')
  await context.route('**/*', async route => {
    const req=route.request(), url=new URL(req.url()), file=url.pathname
    if (url.origin!==base) return route.abort()
    const key = file.slice(prefix.length)
    if (req.method()==='GET') {
      if (req.resourceType()==='document' && file.startsWith('/lab/')) return route.fulfill({path:path.join(dist,'index.html')})
      if (/^\/lab\/assets\/[\w-]+\.(css|js|svg|woff2)$/.test(file)) return route.fulfill({path:path.join(dist,file.slice(5))})
      const json = {
        [detail+'/gpu-credits']:require('../local/browser/credits.cjs').credits(),
        '/admin/resource-templates':{items:[]},
        '/me':admin, '/me/storage-access':{datasets:false,models:false,exchange_bytes:0},
        '/training/capabilities':{enabled:false}, '/admin/users':{items:[user],next_cursor:null},
        '/admin/members':{enabled:true,profiles,items,services},[detail]:{...user,monthly_credits:60,settings_revision:'review-'+user.subject.status,gpu_access_managed:true},
        [detail+'/onboarding']:{stage:'available',options:profiles},
      }[key]
      if (json) return route.fulfill({json})
    }
    if (req.method()==='POST' && key.startsWith('/admin/')) {
      const body=req.postDataJSON()
      assert.equal(req.headers()['x-lab-csrf'],admin.csrf_token)
      if (key==='/admin/members') {
        assert(body.password===password && !('email' in body))
        const { password:removed, ...draft }=body
        assert.deepEqual(draft.services,{gpus:2,exchange:true,projects:true,advisors:selected})
        const account={...draft,stage:'waiting'}
        items.push(account)
        services.students.push({
          id:draft.request_id,username:draft.username,revision:1,stage:'queued',busy:false,storage_busy:false,compute:true,
          settings:draft.services,observed:{training:false,exchange:false,projects:false},
        })
        return route.fulfill({status:201,json:account})
      }
      const plan=services.students.find(p=>key==='/admin/student-services/'+p.id)
      assert(plan && plan.username===body.username && plan.revision===body.revision)
      const requestKey=req.headers()['idempotency-key']
      assert(requestKey && !keys.has(requestKey))
      keys.add(requestKey)
      changes.push(body.action)
      if (body.action==='graduate') {
        assert.equal(plan,active)
        assert(!active.busy && active.username===body.confirm)
        user.subject.status='suspended'
        active.retirement=active.stage='graduated'
        active.completed_at=new Date().toISOString()
      } else {
        assert.equal(body.action,'save')
        plan.settings=body.settings
        plan.stage='queued'
      }
      plan.revision++
      return route.fulfill({status:202,json:{accepted:true}})
    }
    errors.push(req.method()+' '+file)
    return route.abort()
  })
  const click = (name, root=page)=>root.getByRole('button',{name,exact:true}).click()
  const modal = page.getByRole('dialog')
  const secret = modal.locator('#initial-password')
  async function screenshot(name) {
    await page.evaluate(()=>document.fonts.ready)
    const diff=await page.evaluate(()=>Math.max(0,...[document.documentElement,...document.querySelectorAll('.modal-body,.member-form,.student-dialog,.student-summary,.waiting-actions')].map(el=>el.scrollWidth-el.clientWidth)))
    assert(diff<=1,'horizontal overflow '+name+' '+diff)
    assert(!(await page.locator('body').innerText()).match(/邮箱|电子邮件|\bemail\b/i))
    await page.screenshot({path:path.join(out,name+'-'+width+'-'+scheme+'.png')})
  }
  try {
    await page.goto(base+'/lab/admin/users')
    await click('新建账号')
    await checkChinese(page)
    const gpu=modal.getByLabel('GPU 权限')
    const advisor=modal.getByLabel('指导老师')
    const exchange=modal.getByRole('checkbox',{name:'实验盘'})
    const projects=modal.getByRole('checkbox',{name:'网盘项目目录'})
    assert.equal(await gpu.inputValue(),'single')
    await screenshot('create')
    await modal.getByLabel(/资源模板/).selectOption('research')
    assert.equal(await gpu.inputValue(),'1')
    await modal.getByLabel(/资源模板/).selectOption('starter')
    assert.equal(await gpu.inputValue(),'single')
    await modal.getByRole('radio',{name:'老师'}).check()
    assert.equal(await modal.locator('.student-fields').count(),0)
    await modal.getByRole('radio',{name:'学生'}).check()
    await modal.getByLabel('账号',{exact:true}).fill('student-79')
    await gpu.selectOption('2')
    await advisor.selectOption(advisors[0].key)
    await advisor.selectOption(advisors[1].key)
    await click('移除导师 周文 · zhou',modal)
    await projects.check()
    assert(!(await exchange.isChecked()))
    await exchange.check()
    await exchange.uncheck()
    assert(await projects.isChecked())
    await exchange.check()
    await modal.getByLabel(/资源模板/).selectOption('none')
    assert.equal(await gpu.count(),0)
    await modal.getByLabel(/资源模板/).selectOption('research')
    assert.equal(await gpu.inputValue(),'2')
    await modal.getByLabel(/姓名/).fill('赵思远')
    const mentorBox=await modal.locator('.student-mentors').boundingBox()
    const selectBox=await advisor.boundingBox()
    assert(mentorBox && selectBox && mentorBox.y >= selectBox.y + selectBox.height
      && Math.abs(mentorBox.x - selectBox.x)<2,'advisor tag must align below selector')
    await screenshot('selected')
    await secret.fill(password)
    await click('创建账号',modal)
    await click('管理权限')
    await gpu.selectOption('1')
    await screenshot('edit')
    await click('保存设置',modal)
    await modal.waitFor({state:'detached'})
    assert.equal(services.students[1].settings.gpus,1)
    await screenshot('members')
    assert.equal(await page.getByLabel('按等级筛选').count(),0)
    assert.doesNotMatch(await page.locator('main').innerText(),/基础成员|GPU 成员|全池成员/)
    const statusFilter = page.getByLabel('按账号状态筛选')
    const waiting = page.getByRole('region',{name:'新账号'})
    await statusFilter.selectOption('suspended')
    await waiting.waitFor({state:'detached'})
    // Pending accounts must reflect the actual selected training mode.
    const queuedMember = services.students[1]
    queuedMember.settings = {...queuedMember.settings, gpus:0, training:'single'}
    queuedMember.revision++
    await page.reload()
    await waiting.getByText(/独立训练/).waitFor()
    await statusFilter.selectOption('suspended')
    await waiting.waitFor({state:'detached'})
    await statusFilter.selectOption('active')
    await waiting.getByText(/独立训练/).waitFor()
    await statusFilter.selectOption('')
    await page.locator('.member-row').click()
    await page.getByRole('region',{name:'学生权限'}).waitFor()
    await page.locator('.student-summary').getByText('训练排队中').waitFor()
    const status = page.getByLabel('门户账号状态')
    assert(await status.isDisabled(), 'a queued job also blocks temporary portal suspension')
    assert(await status.locator('option[value=suspended]').evaluate(item=>item.disabled))
    const statusBox = await status.boundingBox()
    const creditBox = await page.getByLabel(/每月 GPU 积分/).boundingBox()
    assert(statusBox && creditBox)
    if (width >= 360) {
      assert(creditBox.x >= statusBox.x + statusBox.width && Math.abs(creditBox.y-statusBox.y)<=1,
        'role-specific help must not lower the adjacent credit input')
    } else {
      assert(creditBox.y > statusBox.y + statusBox.height, 'single column must not overlap')
    }
    await screenshot('detail')
    await click('管理权限')
    const graduate=modal.getByRole('button',{name:'毕业停用',exact:true})
    const save=modal.getByRole('button',{name:'保存设置',exact:true})
    assert(await graduate.isDisabled())
    await modal.getByText('训练排队中').waitFor()
    await modal.getByText(/取消排队/).waitFor()
    await exchange.uncheck()
    assert(await save.isDisabled())
    await screenshot('busy')
    await click('取消',modal)
    active.activity = {workspace:false, gpu_held:true}
    active.settings = {...active.settings, exchange:false}
    await page.reload()
    await click('管理权限')
    await modal.getByText('GPU 额度尚未释放').waitFor()
    await projects.uncheck()
    assert(await save.isDisabled(),'observed exchange is closing, still not safe to retry a change')
    await click('取消',modal)
    active.settings = {...active.settings, exchange:true}
    active.activity = {workspace:false, gpu_held:false}
    active.busy=false
    active.storage_busy=true
    await page.reload()
    await status.waitFor()
    assert(await status.isEnabled(), 'the busy guard ends when the job finishes')
    await click('管理权限')
    assert(await graduate.isDisabled())
    await modal.getByText(/个人盘正在配置/).waitFor()
    await click('取消',modal)
    active.storage_busy=false
    // Portal-only suspension must still allow a confirmed graduation. No
    // quota changes or restoration are needed just to disable the other logins.
    user.subject.status='suspended'
    await page.reload()
    await page.getByRole('button',{name:'毕业停用',exact:true}).click()
    await modal.getByText(/保留个人盘/).waitFor()
    assert.equal(await gpu.count(),0)
    assert(await modal.getByRole('button',{name:'确认毕业停用'}).isDisabled())
    await click('取消',modal)
    assert.deepEqual(changes,['save'])
    user.subject.status='active'
    await page.reload()
    await click('管理权限')
    await graduate.click()
    const confirm=modal.getByRole('button',{name:'确认毕业停用'})
    const login=modal.getByLabel(/输入账号/)
    assert(await confirm.isDisabled())
    await login.fill('wrong')
    assert(await confirm.isDisabled())
    await login.clear()
    await screenshot('confirm')
    await login.fill(active.username)
    await confirm.click()
    await page.getByText(/网盘访问已关闭/).waitFor()
    assert.equal(await page.getByRole('button',{name:'重置密码'}).count(),0)
    assert.equal(await page.getByRole('button',{name:'管理权限'}).count(),0)
    await page.locator('.member-title').getByText('已毕业',{exact:true}).waitFor()
    assert.equal(await page.getByRole('button',{name:'保存额度'}).count(),0)
    assert(!(await page.locator('.member-id summary').innerText()).includes('GPU'))
    await screenshot('done')
    assert.deepEqual(changes,['save','graduate'])
    assert(!await page.evaluate(value=>JSON.stringify([localStorage,sessionStorage]).includes(value),password))
    assert.deepEqual(errors,[])
    console.log('PASS create, edit before login, busy guard, typed graduation and retained data',width,scheme)
  } catch (err) {
    console.error(errors)
    await page.screenshot({path:path.join(out,'failure.png'),mask:[secret]})
    throw err
  } finally {await context.close()}
}

async function main() {
  const browser=await launchPreview()
  try {
    for (const [width,scheme] of [[1360,'light'],[390,'dark'],[320,'light'],[1024,'dark']]) await verify(browser,width,scheme)
  } finally {await browser.close()}
}

main().catch(e=>{console.error(e.message.slice(0,230),e.stack.split('\n').find(l=>l.includes('ui.cjs:')));process.exitCode=1})
