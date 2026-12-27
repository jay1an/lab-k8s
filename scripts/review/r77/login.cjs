const { launchPreview } = require('../local/browser/launch.cjs')
const crypto = require('node:crypto')
const { testCloudLogout } = require('./cloud-logout.cjs')
const assert = require('node:assert/strict')
const spec = JSON.parse(require('node:fs').readFileSync(0, 'utf8'))

async function signIn(browser, row) {
  const context = await browser.newContext({locale:'zh-CN'})
  const page = await context.newPage()
  const coderLogin = spec.coder+'/api/v2/users/oidc/callback?redirect=%2Fapi%2Fv2%2Fusers%2Fme'
  let step = 'login'
  try {
    page.setDefaultTimeout(9000)
    if (row.cloud) assert.equal(new URL(row.cloud).hostname,'127.0.0.1')
    await page.goto(row.cloud ? row.cloud+'/index.php/apps/user_oidc/login/1' : coderLogin)
    assert.equal(new URL(page.url()).origin, spec.issuer)
    await page.locator('#username').fill(row.name)
    assert.equal(await page.locator('[type=email]').count(),0)
    assert.equal(await page.locator('a[href*="login-actions/reset-credentials"]').count(),0)
    assert.equal(await page.locator('a[href*="login-actions/registration"]').count(),0)
    assert(!(await page.locator('body').innerText()).match(/邮箱|电子邮件|\bemail\b/i))
    await page.locator('#password').fill(row.initial)
    step = 'change required'
    await page.locator('#kc-login').click()
    const password = crypto.randomBytes(15).toString('hex')
    await page.locator('#password-new').fill(password)
    await page.locator('#password-confirm').fill(password)
    step = 'callback'
    // First login provisions the Cloud user and DAV home synchronously.
    await page.locator('form [type=submit]').first().click({timeout:row.cloud ? 45000 : 9000})
    if (row.cloud) {
      step='Cloud profile'
      await page.waitForURL(row.cloud+'/**', {timeout:45000})
      const self = await context.request.get(row.cloud+'/ocs/v2.php/cloud/user?format=json',
        {headers:{'OCS-APIRequest':'true','Accept':'application/json'}})
      assert.equal(self.status(),200)
      const member = (await self.json()).ocs.data
      const mapped = key=>crypto.createHash('sha256').update('1_0_'+key).digest('hex')
      assert.equal(member.id,mapped(row.subject))
      assert.equal(member['display-name'] ?? member.displayname, row.fullName)
      assert.deepEqual(member.groups,[mapped(row.role==='student'?'/lab-students':'/lab-teachers')])
      step='Cloud personal directory'
      const csrf = await context.request.get(row.cloud+'/index.php/csrftoken')
      assert.equal(csrf.status(),200)
      const home=row.cloud+'/remote.php/dav/files/'+member.id+'/'
      const headers={'X-Requested-With':'XMLHttpRequest',requesttoken:(await csrf.json()).token}
      const files=await context.request.fetch(home,{method:'PROPFIND',headers:{...headers,Depth:'0'}})
      if (files.status()!==207) console.error('Cloud DAV status',files.status())
      assert.equal(files.status(),207)
      if (row.marker) {
        const marker = home+'identity-test.txt'
        if (!row.expected) {
          const created=await context.request.put(marker,{
            headers:{...headers,'If-None-Match':'*'}, data:row.marker,
          })
          assert.equal(created.status(),201)
        }
        const retained=await context.request.get(marker,{headers})
        assert.equal(retained.status(),200)
        assert.equal(await retained.text(),row.marker)
        if (row.expected) console.log('PASS same personal file contents after name correction')
      }
      step='Archive role and name verification'
      const papers = row.cloud+'/index.php/apps/lab_papers/api/v2/'
      const profile = await context.request.get(papers+'me', {headers})
      assert.equal(profile.status(), 200)
      const {profile: person, capabilities} = (await profile.json()).data
      assert.equal(person.uid, member.id)
      assert.equal(person.named, !!row.display)
      assert.equal(capabilities.create, row.role === 'student')
      if (!row.display) {
        const draft = await context.request.post(papers+'papers', {headers, data:{title:'Draft before profile update'}})
        assert.equal(draft.status(),201)
        const {id, revision} = (await draft.json()).data
        const send = await context.request.post(papers+'papers/'+id+'/submit', {headers, data:{revision}})
        assert.equal(send.status(),400)
        assert.equal((await send.json()).error.code,'names_required')
        console.log('PASS an account handle can draft but cannot submit as a personal name')
      }
      console.log('PASS Cloud first, exact identity, role and personal files',row.role)
      step='SSO from Cloud to Coder'
      await page.goto(coderLogin)
    }
    await page.waitForURL(spec.coder+'/**')
    const identity = await context.request.get(spec.coder+'/api/v2/users/me')
    assert.equal(identity.status(),200)
    const user = await identity.json()
    assert.equal(user.login_type,'oidc')
    assert.equal(user.username,row.name)
    assert.equal(user.name,row.fullName)
    if (row.expected) assert.equal(user.id,row.expected)
    assert.equal(user.roles.length,0)
    step='portal binding'
    const replies = await Promise.all(Array.from({length:6},()=>context.request.get(spec.api+'/me')))
    for (const reply of replies) {
      if(reply.status()!==200) console.error('portal',reply.status(),(await reply.json()).code)
      assert.equal(reply.status(),200)
      const me = await reply.json()
      assert(!JSON.stringify(me).includes('@users.coder.invalid'))
      assert.equal(me.subject.coder_user_id,user.id)
      assert.equal(me.subject.academic_role,row.role)
      assert.equal(me.subject.display_name||'',row.display)
      assert.equal(me.subject.is_admin,false)
      if (row.profile==='none') assert.equal(me.home.status,'NOT_CONFIGURED')
      else assert.notEqual(me.home.status,'NOT_CONFIGURED')
    }
    assert.equal((await context.request.get(spec.api+'/admin/members')).status(),403)
    if (row.cloud && row.marker && !row.expected) {
      step = 'Cloud session logout'
      await testCloudLogout(browser, context, row, spec.issuer, password)
    }
    console.log('PASS OIDC, first password, parallel portal sign-in, role and visibility',row.role,row.profile)
  } catch (error) {
    console.error('Failed step',step,new URL(page.url()).pathname, error.code || error.name, error.stack.split('\n').find(l=>l.includes('login.cjs:')))
    throw new Error('isolated login failed')
  } finally {
    await context.close()
  }
}

async function main() {
  for (const url of [spec.api,spec.issuer,spec.coder]) assert.equal(new URL(url).hostname,'127.0.0.1')
  const browser = await launchPreview({loopback:true})
  try {
    for(const row of spec.cases) await signIn(browser,row)
  } finally {
    await browser.close()
  }
}

main().catch(()=>{process.exitCode=1})
