// Live pilot only. Use an ephemeral browser and never log URLs, cookies or form data.
const load = require('node:module').createRequire(process.cwd() + '/package.json')
const {chromium} = load('playwright-core')
const chrome = load('@sparticuz/chromium')
const fs = require('node:fs')
const crypto = require('node:crypto')
const path = require('node:path')
const coder = 'https://coder.lab.apple1ab.site'
const cloud = 'https://cloud.lab.apple1ab.site'
const idp = 'https://idp.lab.apple1ab.site'
const origins = [coder, cloud, idp]
const mapped = value => crypto.createHash('sha256').update('1_0_' + value).digest('hex')
let step = 'browser'
function check(condition) { if (!condition) throw new Error('check failed') }

async function verify() {
  const name=process.argv.find(arg=>arg.startsWith('--member='))?.slice(9) || 'r44qaabf396'
  check(['r22a','r22b','r44qaabf396'].includes(name))
  const file=name==='r44qaabf396'?'r44-live.LoLYK9Ot/private/account.json':'prepare-home-r22f/private/accounts.json'
  const input=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../../target',file)))
  const account=input.accounts ? input.accounts.find(a=>a.username===name) : input
  check(account.username===name && !account.is_admin)
  check(name==='r44qaabf396' || !process.argv.includes('--trial-file'))
  const rules = process.argv.includes('--dns') ? '' : origins.map(o => 'MAP ' + new URL(o).hostname + (process.argv.includes('--edge02') ? ' 192.168.1.206' : ' 192.168.1.205')).join(',')
  const env = Object.fromEntries(Object.entries(process.env).filter(([k])=> !/^(all|https?)_proxy$/i.test(k)))
  const browser = await chromium.launch({executablePath: await chrome.executablePath(),env,
    args: [...(rules ? ['--host-resolver-rules='+rules] : []),'--no-proxy-server','--disable-quic',...chrome.args.filter(a=> !/insecure|disable-web-security|ignore-certificate/.test(a)),
      ]})
  try {
    const ctx = await browser.newContext({serviceWorkers:'block'})
    await ctx.route('**/*', route => origins.includes(new URL(route.request().url()).origin)
      ? route.continue() : route.abort())
    const page = await ctx.newPage()
    page.on('requestfailed',r=>{if (r.isNavigationRequest()) console.log('navigation',new URL(r.url()).origin,r.failure()?.errorText)})
    page.setDefaultTimeout(20000)
    step = 'Coder -> Keycloak'
    await page.goto(coder+'/api/v2/users/oidc/callback?redirect=%2Flab%2F')
    await page.locator('#username').waitFor()
    check(page.url().startsWith(idp+'/realms/lab-candidate/'))
    step = 'Keycloak form target'
    const action = await page.locator('#password').evaluate(el => el.form.action)
    check(action.startsWith(idp+'/realms/lab-candidate/login-actions/'))
    await page.fill('#username',account.username)
    await page.fill('#password',account.password)
    step = 'Coder session'
    await page.click('#kc-login')
    await page.waitForURL(coder+'/lab/**')
    const identity = await page.evaluate(async () => (await (await fetch('/api/v2/users/me')).json()).id)
    check(identity === account.coder_user_id)
    console.log('PASS Coder student identity')
    step = 'Nextcloud SSO'
    let auth = false, callback = false, secondForm = false
    page.on('request',req => {
      const url = new URL(req.url())
      if (url.origin === idp && url.searchParams.get('client_id') === 'nextcloud') auth = true
      if (url.origin === idp && req.method() === 'POST') secondForm = true
      if (url.origin === cloud && url.pathname === '/apps/user_oidc/code' && url.searchParams.has('code')) callback = true
    })
    await page.goto(cloud+'/',{waitUntil:'domcontentloaded'})
    console.log('SSO redirects', {auth,callback,secondForm,cloud:new URL(page.url()).origin===cloud})
    check(auth && callback && !secondForm && new URL(page.url()).origin===cloud)
    step = 'Nextcloud identity'
    const info = await page.evaluate(async () => {
      const user = await fetch('/ocs/v2.php/cloud/user?format=json',{headers:{'OCS-APIRequest':'true'}})
      const {id,groups}=(await user.json()).ocs.data
      return {id,groups}
    })
    check(info.id === mapped(account.idp_user_id) && info.groups.length===1 &&
      info.groups[0]===mapped('/lab-students'))
    console.log('PASS one password entry, same Keycloak subject, student only')
    step = 'Files'
    await page.goto(cloud+'/apps/files/',{waitUntil:'domcontentloaded'})
    const status = await page.evaluate(async uid => {
      const result=await fetch('/remote.php/dav/files/'+uid+'/',{method:'PROPFIND',
        headers:{Depth:'0',requesttoken:document.querySelector('head').dataset.requesttoken,
        'X-Requested-With':'XMLHttpRequest'}})
      return result.status
    },info.id)
    console.log('WebDAV root status',status)
    check(status===207)
    if (process.argv.includes('--trial-file')) {
      step = 'temporary student file'
      const result = await page.evaluate(async uid => {
        const name = 'r45-sso-' + crypto.randomUUID() + '.txt'
        const url = '/remote.php/dav/files/'+uid+'/'+name
        const headers = {requesttoken: document.head.dataset.requesttoken,
          'X-Requested-With':'XMLHttpRequest'}
        const body = 'R45 SSO trial ' + crypto.randomUUID()
        const put = await fetch(url,{method:'PUT',headers:{...headers,'If-None-Match':'*'},body,redirect:'error'})
        const status = {put:put.status}
        if (put.status !== 201) return status
        const read = await fetch(url,{headers,cache:'no-store',redirect:'error'})
        status.get = read.status
        status.same = read.ok && await read.text() === body
        const tag = read.headers.get('etag')
        if (status.same && tag) {
          status.cleanup = (await fetch(url,{method:'DELETE',headers:{...headers,'If-Match':tag},redirect:'error'})).status
        }
        if (status.cleanup!==204) status.trial = name
        return status
      },info.id)
      console.log('Trial file',result)
      check(result.put===201 && result.get===200 && result.same && result.cleanup===204)
    }
  } finally { await browser.close() }
}
verify().catch(err=>{console.error('FAIL',step,err.name,String(err.message).match(/net::ERR_[A-Z_]+/)?.[0]);process.exitCode=1})
