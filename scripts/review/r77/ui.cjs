/** Build verification using local assets and synthetic members. No external requests. */
const fs = require('node:fs')
const path = require('node:path')
const crypto = require('node:crypto')
const assert = require('node:assert/strict')
const { launchPreview, checkChinese } = require('../local/browser/launch.cjs')
const [dist='target/r77-preview/dist', out='target/r77-preview/screens'] = process.argv.slice(2)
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
  const items = [{username:'lin-xy',display_name:'林晓雨',role:'student',profile:'research',
    request_id:crypto.randomUUID(),coder_user_id:user.subject.coder_user_id,stage:'linked'}]
  const names = require('./member-name.cjs').nameChanges(items, user.subject)
  let writes = 0
  const detail = '/admin/users/'+user.subject.coder_user_id
  let failOnce = true
  let membersUnavailable = false
  let loginProblem = 'member_pending'
  let strayRow = false
  const password = crypto.randomBytes(10).toString('hex')
  await context.route('**/*', async route => {
    const req=route.request(), url=new URL(req.url()), file=url.pathname
    if (url.origin!==base) return route.abort()
    const key = file.slice(prefix.length)
    if (req.method()==='GET') {
      if (req.resourceType()==='document' && file.startsWith('/lab/')) return route.fulfill({path:path.join(dist,'index.html')})
      if (/^\/lab\/assets\/[\w-]+\.(css|js|svg|woff2)$/.test(file)) return route.fulfill({path:path.join(dist,file.slice(5))})
      if (loginProblem && key==='/me') {
        return route.fulfill({status:409,json:{code:'CONFLICT',details:{reason:loginProblem}}})
      }
      if (membersUnavailable && key==='/admin/members') {
        return route.fulfill({status:503,json:{code:'UNAVAILABLE'}})
      }
      if (key === '/admin/audit') {
        const actions = url.searchParams.getAll('action')
        const items = ['member.name.updated', 'home.resize.ready', 'student.graduated', 'training.succeeded']
          .filter(action => !actions.length || actions.includes(action))
          .map(action => ({action, occurred_at:'2026-12-21T12:30:00Z', id:crypto.randomUUID(),
            actor_id:admin.subject.coder_user_id, subject_id:user.subject.coder_user_id, decision:'info'}))
        return route.fulfill({json:{items,next_cursor:null}})
      }
      const roster = strayRow ? [user, {...user, subject:{...user.subject,
        username:'student-23',display_name:'',coder_user_id:crypto.randomUUID()}}] : [user]
      const json = {
        [detail+'/gpu-credits']:require('../local/browser/credits.cjs').credits(),
        '/admin/resource-templates':{items:[]},
        '/me':admin, '/me/storage-access':{datasets:false,models:false,exchange_bytes:0},
        '/training/capabilities':{enabled:false}, '/admin/users':{items:roster,next_cursor:null},
        '/admin/members':{enabled:true,profiles,items:items.map(row=>
          row.stage==='incomplete' ? row : {name_revision:1,...row})},[detail]:{...user,settings_revision:'review-'+user.subject.status},
        [detail+'/onboarding']:{stage:'available',options:profiles},
      }[key]
      if (json) return route.fulfill({json})
    }
    if (req.method()==='POST' && file.startsWith(prefix+'/admin/members')) {
      const body=req.postDataJSON()
      assert.equal(req.headers()['x-lab-csrf'],admin.csrf_token)
      assert(!req.headers()['idempotency-key'])
      if (key.endsWith('/display-name')) return names.handle(key, body, route)
      assert(body.password===password && !('email' in body))
      writes++
      if (key.endsWith('/password')) {
        assert.equal(body.username,items.find(row=>key.includes(row.request_id)).username)
        return route.fulfill({json:{change_required:true}})
      }
      const { password:removed, ...draft }=body
      if (draft.username==='lin-xy') {
        return route.fulfill({status:409,json:{code:'CONFLICT',details:{reason:'taken'}}})
      }
      if (failOnce) {
        failOnce=false
        strayRow=true
        items.push({...draft,stage:'incomplete'})
        return route.fulfill({status:503,json:{code:'UNAVAILABLE',details:{reason:'provisioning'}}})
      }
      const item=items.find(row=>row.request_id===draft.request_id)
      if (item) {
        assert.deepEqual(item,{...draft,stage:item.stage})
        if (item.stage==='waiting') return route.fulfill({json:{...item,replayed:true}})
        item.stage='waiting'
        strayRow=false
      } else items.push({...draft,stage:'waiting'})
      if (draft.username==='retry-me') return route.abort()
      return route.fulfill({status:201,json:{...draft,stage:'waiting'}})
    }
    errors.push(req.method()+' '+file)
    return route.abort()
  })
  const click = (name, root=page)=>root.getByRole('button',{name,exact:true}).click()
  const modal = page.getByRole('dialog')
  const secret = modal.locator('#initial-password')
  async function screenshot(name) {
    await page.evaluate(()=>document.fonts.ready)
    const diff=await page.evaluate(()=>Math.max(0,...[document.documentElement,...document.querySelectorAll('.modal-body,.member-form')].map(el=>el.scrollWidth-el.clientWidth)))
    assert(diff<=1,'horizontal overflow '+name+' '+diff)
    assert(!(await page.locator('body').innerText()).match(/邮箱|电子邮件|\bemail\b/i))
    await page.screenshot({path:path.join(out,name+'-'+width+'-'+scheme+'.png')})
  }
  try {
    await page.goto(base+'/lab/admin/users')
    await page.getByText('账号尚未开通').waitFor()
    assert.equal(await page.getByRole('button',{name:'退出登录'}).count(),1)
    loginProblem='member_changed'
    await click('重试')
    await page.getByText('账号信息有变动').waitFor()
    await screenshot('changed')
    loginProblem=''
    await click('重试')
    await click('新建账号')
    await checkChinese(page)
    assert(await modal.getByRole('radio',{name:'学生'}).isChecked())
    await screenshot('create')
    const login=modal.getByLabel('账号',{exact:true})
    // Opening the dialog must not schedule a focus change for the next
    // frame. Fast password input belongs only in the password field.
    assert(await login.evaluate(node=>node===document.activeElement))
    assert(await secret.evaluate(async node=>{
      node.focus()
      await new Promise(resolve=>requestAnimationFrame(resolve))
      return node===document.activeElement
    }))
    const long='2'.repeat(33)
    await login.fill(long)
    assert.equal(await login.inputValue(),long)
    await secret.fill(password)
    await click('创建账号',modal)
    await modal.getByText(/账号需为 3 至 32/).waitFor()
    assert.equal(await login.getAttribute('aria-invalid'),'true')
    await secret.clear()
    await screenshot('invalid')
    await secret.fill(password)
    assert.equal(writes,0)
    await login.evaluate(el=>{
      const clipboardData = new DataTransfer()
      clipboardData.setData('text','20251002\n20251003')
      el.dispatchEvent(new ClipboardEvent('paste',{clipboardData,bubbles:true,cancelable:true}))
    })
    await modal.getByText('请一次粘贴一个账号。').waitFor()
    assert.equal(await login.inputValue(),'')
    await login.fill('student-23')
    const display=modal.getByLabel(/姓名/)
    await display.fill('赵'.repeat(65))
    assert.equal((await display.inputValue()).length,65)
    await click('创建账号',modal)
    await modal.getByText(/姓名最多可填 64/).waitFor()
    assert.equal(writes,0)
    await display.fill('周若宁')
    assert.equal(await modal.getByRole('alert').count(),0)
    await secret.clear()
    await modal.locator('select').selectOption('research')
    await screenshot('options')
    await secret.fill(password)
    await click('显示密码',modal)
    assert.equal(await secret.getAttribute('type'),'text')
    await click('隐藏密码',modal)
    await click('创建账号',modal)
    await modal.getByText(/暂时无法确认创建结果/).waitFor()
    await modal.getByRole('button',{name:'重试创建'}).waitFor()
    assert.equal(await login.count(),0)
    assert.equal(writes,1)
    await modal.getByText('student-23',{exact:true}).waitFor()
    await click('取消',modal)
    await click('继续创建')
    assert.equal(await secret.inputValue(),'')
    await secret.fill(password)
    await click('继续创建',modal)
    await page.getByText(/已创建学生账号 student-23/).waitFor()
    assert.equal(items[1].profile,'research')
    await click('新建账号')
    await modal.getByRole('radio',{name:'老师'}).check()
    await modal.getByLabel('账号',{exact:true}).fill('teacher-24')
    assert.equal(await modal.locator('select').count(),0)
    await screenshot('teacher')
    await secret.fill(password)
    await click('创建账号',modal)
    await page.getByText(/已创建老师账号 teacher-24/).waitFor()
    assert.equal(items[2].profile,'none')
    await page.getByText('待进入门户',{exact:true}).nth(1).waitFor()
    await screenshot('list')
    await page.getByRole('button',{name:'重置密码'}).first().click()
    assert(await secret.evaluate(node=>node===document.activeElement))
    await screenshot('reset')
    await secret.fill(password)
    await click('确认重置',modal)
    await page.getByText(/已重置 student-23/).waitFor()
    membersUnavailable=true
    await page.getByText('林晓雨',{exact:true}).click()
    await page.getByText('账号信息暂时不可用').waitFor()
    assert.equal(await page.getByRole('button',{name:'重置密码'}).count(),0)
    membersUnavailable=false
    await click('重试')
    await click('重置密码')
    await secret.fill(password)
    await click('确认重置',modal)
    await page.getByText(/已重置 lin-xy/).waitFor()
    // The common student flow needs only a student number and an initial password.
    await page.goto(base+'/lab/admin/users')
    await click('新建账号')
    await modal.getByLabel('账号',{exact:true}).fill('2026100299')
    await secret.fill(password)
    await click('创建账号',modal)
    await page.getByText(/已创建学生账号 2026100299/).waitFor()
    assert.equal(items[3].role,'student')
    assert.equal(items[3].profile,'starter')
    assert.equal(items[3].display_name,'')
    assert.equal(writes,6)
    // A duplicate can be edited. A success whose reply was lost must be
    // replayed using the original request ID, without another password write.
    await click('新建账号')
    await login.fill('lin-xy')
    await secret.fill(password)
    await click('创建账号',modal)
    assert((await login.inputValue())==='lin-xy','unexpected input in account field')
    await modal.getByText(/这个账号已存在/).waitFor()
    assert.equal(await login.getAttribute('aria-invalid'),'true')
    await login.fill('retry-me')
    await click('创建账号',modal)
    await modal.getByText(/暂时无法确认创建结果/).waitFor()
    assert.equal(await login.count(),0)
    await click('重试创建',modal)
    await page.getByText('retry-me 已创建，本次未更改密码。').waitFor()
    assert.equal(items.filter(row=>row.username==='retry-me').length,1)
    await names.verify({ click, page, modal, screenshot })
    await page.goto(base+'/lab/admin/audit')
    const audit = page.locator('.audit-events summary strong')
    await audit.nth(3).waitFor()
    const filter = page.getByLabel('按动作筛选')
    assert.equal(await filter.locator('optgroup').count(), 6)
    assert.deepEqual(await audit.allTextContents(), ['更新姓名', '个人盘扩容完成', '毕业停用完成', 'GPU 任务 · 已完成'])
    // Changing filters first clears the old rows. That intermediate blank
    // list says nothing about the eventual response or its rendered count.
    const filtered = page.waitForResponse(response => {
      const url = new URL(response.url())
      return url.pathname === prefix + '/admin/audit' &&
        url.searchParams.get('action') === 'member.name.updated' && response.ok()
    })
    await Promise.all([filtered, filter.selectOption('member.name.updated')])
    await audit.nth(1).waitFor({state:'detached'})
    await audit.first().waitFor()
    assert.deepEqual(await audit.allTextContents(), ['更新姓名'])
    await screenshot('audit')
    assert.equal(writes,9)
    assert(!await page.evaluate(value=>JSON.stringify([localStorage,sessionStorage]).includes(value),password))
    assert.deepEqual(errors,[])
    console.log('PASS browser create, resume, teacher, both reset paths',width,scheme)
  } catch (err) {
    console.error(errors)
    await page.screenshot({path:path.join(out,'failure.png'),mask:[secret,modal.getByLabel('账号',{exact:true})]})
    throw err
  } finally {await context.close()}
}

async function main() {
  const browser=await launchPreview()
  try {
    for (const [width,scheme] of [[1360,'light'],[375,'dark'],[320,'light'],[1024,'dark']]) await verify(browser,width,scheme)
  } finally {await browser.close()}
}

main().catch(e=>{console.error(e.message.slice(0,230),e.stack.split('\n').find(l=>l.includes('ui.cjs:')));process.exitCode=1})
