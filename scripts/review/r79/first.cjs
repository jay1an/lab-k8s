/** First OIDC password change for the one R79 acceptance account.
 * Do not persist credentials in logs, browser profiles, screenshots or artifacts.
 */
const fs = require('node:fs')
const assert = require('node:assert/strict')
const { chromium, chrome } = require('../local/browser/launch.cjs').browserTools()
const row = JSON.parse(fs.readFileSync(0,'utf8'))
const coder = 'https://coder.lab.apple1ab.site'
const idp = 'https://idp.lab.apple1ab.site'
const cloud = 'https://cloud.lab.apple1ab.site'
const base = coder+'/api/v2/lab/platform'
let stage = 'preflight'

async function first() {
  assert(/^r79qa-[a-f0-9]{10}$/.test(row.username))
  const hosts = [coder,idp,cloud]
  const rules = hosts.map(url=>'MAP '+new URL(url).hostname+' 192.168.1.206').join(',')
  const browser = await chromium.launch({
    executablePath:await chrome.executablePath(),
    env:Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
    args:['--disable-http2','--host-resolver-rules='+rules,'--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))],
  })
  try {
    const ctx = await browser.newContext({locale:'zh-CN',serviceWorkers:'block'})
    await ctx.route('**/*',route=>{
      const req=route.request(),url=new URL(req.url())
      if(!hosts.includes(url.origin)) return route.abort()
      if (['HEAD','GET'].includes(req.method()) || (req.method()==='POST' && url.origin===idp
        && url.pathname.startsWith('/realms/lab-candidate/login-actions/'))) return route.continue()
      return route.abort()
    })
    const page=await ctx.newPage()
    page.setDefaultTimeout(18000)
    stage='coder-oidc'
    await page.goto(coder+'/api/v2/users/oidc/callback?redirect=%2Fapi%2Fv2%2Fusers%2Fme')
    assert.equal(new URL(page.url()).origin,idp)
    stage='password'
    await page.locator('#username').fill(row.username)
    assert.equal(await page.locator('input[type=email]').count(),0)
    await page.locator('#password').fill(row.initial)
    await page.locator('#kc-login').click()
    stage='change'
    await page.locator('#password-new').fill(row.password)
    await page.locator('#password-confirm').fill(row.password)
    await page.locator('form [type=submit]').first().click()
    stage='coder-return'
    await page.waitForURL(coder+'/**')
    const response=await ctx.request.get(coder+'/api/v2/users/me',{maxRedirects:0})
    assert.equal(response.status(),200)
    const user=await response.json()
    assert.equal(user.username,row.username)
    assert.equal(user.login_type,'oidc')
    assert.equal(user.roles.length,0)
    stage='student-subject'
    const self=await ctx.request.get(base+'/me',{maxRedirects:0})
    assert.equal(self.status(),200)
    const me=await self.json()
    assert.equal(me.subject.coder_user_id,user.id)
    assert.equal(me.subject.academic_role,'student')
    assert.equal(me.subject.is_admin,false)
    assert.equal((await ctx.request.get(base+'/admin/members',{maxRedirects:0})).status(),403)
    assert.equal(me.usage.limits.gpu_standard,1)
    console.log('PASS controlled first OIDC password change, student quota and administrator denial')
    stage='cloud-sso'
    const callback = page.waitForResponse(r=>r.url().startsWith(cloud+'/apps/user_oidc/code?'))
    await page.goto(cloud+'/apps/user_oidc/login/1',{waitUntil:'commit'})
    assert.equal((await callback).status(),303)
    const who=await ctx.request.get(cloud+'/ocs/v2.php/cloud/user?format=json',
      {headers:{'OCS-APIRequest':'true','Accept':'application/json'},maxRedirects:0})
    assert.equal(who.status(),200)
    const info=(await who.json()).ocs.data
    assert.equal(info.id,row.uid)
    assert.deepEqual(info.groups,[row.student])
    console.log('PASS first Nextcloud login with existing Keycloak session, same student')
    await ctx.close()
  } finally {
    await browser.close()
  }
}
first().catch(error=>{
  // Playwright exception strings can contain complete authorization URLs.
  console.error('R79 first sign in',stage,error.name,error.stack.split('\n').find(l=>l.includes('first.cjs:')))
  process.exitCode=1
})
