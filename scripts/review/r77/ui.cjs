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
  let writes = 0
  const detail = '/admin/users/'+user.subject.coder_user_id
  let failOnce = true
  const password = crypto.randomBytes(10).toString('hex')
  await context.route('**/*', async route => {
    const req=route.request(), url=new URL(req.url()), file=url.pathname
    if (url.origin!==base) return route.abort()
    const key = file.slice(prefix.length)
    if (req.method()==='GET') {
      if (req.resourceType()==='document' && file.startsWith('/lab/')) return route.fulfill({path:path.join(dist,'index.html')})
      if (/^\/lab\/assets\/[\w-]+\.(css|js|svg|woff2)$/.test(file)) return route.fulfill({path:path.join(dist,file.slice(5))})
      const json = {
        '/me':admin, '/me/storage-access':{datasets:false,models:false,exchange_bytes:0},
        '/training/capabilities':{enabled:false}, '/admin/users':{items:[user],next_cursor:null},
        '/admin/members':{enabled:true,profiles,items},[detail]:user,
        [detail+'/onboarding']:{stage:'available',options:profiles},
      }[key]
      if (json) return route.fulfill({json})
    }
    if (req.method()==='POST' && file.startsWith(prefix+'/admin/members')) {
      const body=req.postDataJSON()
      assert.equal(req.headers()['x-lab-csrf'],admin.csrf_token)
      assert(!req.headers()['idempotency-key'])
      assert(body.password===password && !('email' in body))
      writes++
      if (key.endsWith('/password')) {
        assert.equal(body.username,items.find(row=>key.includes(row.request_id)).username)
        return route.fulfill({json:{change_required:true}})
      }
      const { password:removed, ...draft }=body
      if (failOnce) {
        failOnce=false
        items.push({...draft,stage:'incomplete'})
        return route.fulfill({status:503,json:{code:'UNAVAILABLE',details:{reason:'provisioning'}}})
      }
      const item=items.find(row=>row.request_id===draft.request_id)
      if (item) {
        assert.equal(item.username,draft.username)
        item.stage='waiting'
      } else items.push({...draft,stage:'waiting'})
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
    await click('新建账号')
    await checkChinese(page)
    assert(await modal.getByRole('radio',{name:'学生'}).isChecked())
    await screenshot('create')
    await modal.getByLabel('账号',{exact:true}).fill('student-23')
    await modal.locator('summary').click()
    await modal.getByLabel(/姓名/).fill('周若宁')
    await modal.locator('select').selectOption('research')
    await screenshot('options')
    await secret.fill(password)
    await click('显示密码',modal)
    assert.equal(await secret.getAttribute('type'),'text')
    await click('隐藏密码',modal)
    await click('创建账号',modal)
    await modal.getByRole('alert').waitFor()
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
    await page.getByText('待首次登录',{exact:true}).nth(1).waitFor()
    await screenshot('list')
    await page.getByRole('button',{name:'重置密码'}).first().click()
    await screenshot('reset')
    await secret.fill(password)
    await click('确认重置',modal)
    await page.getByText(/已重置 student-23/).waitFor()
    await page.getByText('林晓雨',{exact:true}).click()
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
    assert(!await page.evaluate(value=>JSON.stringify([localStorage,sessionStorage]).includes(value),password))
    assert.deepEqual(errors,[])
    console.log('PASS browser create, resume, teacher, both reset paths',width,scheme)
  } catch (err) {
    console.error(errors)
    await page.screenshot({path:path.join(out,'failure.png'),mask:[secret]})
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
