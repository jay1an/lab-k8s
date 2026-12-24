const { launchPreview } = require('../local/browser/launch.cjs')
const crypto = require('node:crypto')
const assert = require('node:assert/strict')
const spec = JSON.parse(require('node:fs').readFileSync(0, 'utf8'))

async function signIn(browser, row) {
  const context = await browser.newContext({locale:'zh-CN'})
  const page = await context.newPage()
  let step = 'login'
  try {
    page.setDefaultTimeout(9000)
    await page.goto(spec.coder+'/api/v2/users/oidc/callback?redirect=%2Fapi%2Fv2%2Fusers%2Fme')
    assert.equal(new URL(page.url()).origin, spec.issuer)
    await page.locator('#username').fill(row.name)
    assert.equal(await page.locator('[type=email]').count(),0)
    assert(!(await page.locator('body').innerText()).match(/邮箱|电子邮件|\bemail\b/i))
    await page.locator('#password').fill(row.initial)
    step = 'change required'
    await page.locator('#kc-login').click()
    const password = crypto.randomBytes(15).toString('hex')
    await page.locator('#password-new').fill(password)
    await page.locator('#password-confirm').fill(password)
    step = 'callback'
    await page.locator('form [type=submit]').first().click()
    await page.waitForURL(spec.coder+'/**')
    const identity = await context.request.get(spec.coder+'/api/v2/users/me')
    assert.equal(identity.status(),200)
    const user = await identity.json()
    assert.equal(user.login_type,'oidc')
    assert.equal(user.username,row.name)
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
      if (row.role==='teacher') assert.equal(me.home.status,'NOT_CONFIGURED')
      else assert.notEqual(me.home.status,'NOT_CONFIGURED')
    }
    assert.equal((await context.request.get(spec.api+'/admin/members')).status(),403)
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
