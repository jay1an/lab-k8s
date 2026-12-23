// GET-only review of native login and recovery. Never enter an account.
const path = require('node:path')
const assert = require('node:assert/strict')
const root = path.resolve(__dirname, '../../..')
const load = require('node:module').createRequire(path.join(root, 'target/sso-browser.VJsZ5H3b/package.json'))
const { chromium } = load('playwright-core'), chrome = load('@sparticuz/chromium')
const [addr, name] = process.argv.slice(2)
const live = addr === '--live'
const portal = 'https://coder.lab.apple1ab.site'
const idp = 'https://idp.lab.apple1ab.site'
const dir = path.join(root, 'target/r67')

async function render() {
  process.umask(0o077)
  assert((live || /^http:\/\/127\.0\.0\.1:\d+$/.test(addr)) && name === 'keycloak.v2')
  const sign = live ? new URL('/api/v2/users/oidc/callback?redirect=%2Flab%2F',portal) :
    new URL('/realms/classroom/protocol/openid-connect/auth', addr)
  if (!live) sign.search = new URLSearchParams({ client_id:'exercise', response_type:'code', scope:'openid',
    redirect_uri:addr+'/end', ui_locales:'zh-CN' })
  const origins = live ? [portal, idp] : [addr]
  const browser = await chromium.launch({ executablePath: await chrome.executablePath(),
    env: { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(all|https?)_proxy$/i.test(k))),
      FONTCONFIG_PATH: path.join(root, 'target/review-fonts') }, args: ['--no-proxy-server',
      ...chrome.args.filter(a => !/insecure|disable-web-security|ignore-certificate/.test(a))] })
  try {
    const ctx = await browser.newContext({ serviceWorkers:'block', locale:'zh-CN', reducedMotion:'reduce' })
    ctx.setDefaultTimeout(7000)
    await ctx.route('**/*', r => origins.includes(new URL(r.request().url()).origin) && r.request().method()==='GET' ?
      r.continue() : r.abort())
    const page = await ctx.newPage()
    await page.goto(sign.href)
    await page.locator('#kc-login').waitFor()
    assert.equal(new URL(page.url()).origin, live ? idp : addr)
    assert.equal(await page.title(),'登录到 实验室门户')
    assert.equal(await page.locator('#kc-header-wrapper').innerText(),'实验室门户')
    assert.equal(await page.locator('a[href*="reset-credentials"]').first().innerText(),'忘记密码？请联系管理员')
    assert(await page.locator('link[rel=stylesheet][href*="/login/keycloak.v2/"]').count() > 0)
    const verify = async (stage, w, colorScheme) => {
      await page.emulateMedia({colorScheme})
      await page.setViewportSize({width:w, height:w > 500 ? 812 : 686})
      await page.waitForFunction(()=>document.fonts.status==='loaded')
      await page.waitForTimeout(150)
      const file = path.join(dir, (live?'live':name)+'-'+stage+'-'+w+'-'+colorScheme+'.png')
      assert(await page.evaluate(()=>[...document.querySelectorAll('input:not([type=hidden]):not([type=submit])')].every(n=>!n.value)))
      await page.screenshot({path:file, fullPage:true})
      const dims = await page.evaluate(() => ({
        overflow:document.documentElement.scrollWidth-innerWidth, height:document.documentElement.scrollHeight,
        controls:['#username','#password','#kc-login'].map(q=> document.querySelector(q)?.offsetHeight ?? 0),
        brand:document.getElementById('kc-header-wrapper')?.innerText.trim(),
      }))
      console.log(stage,w,colorScheme,'overflow',dims.overflow,'height',dims.height)
      assert.equal(dims.overflow,0)
      assert(dims.controls[0] >= 32)
      if (stage.startsWith('login')) assert(dims.controls.every(n=>n>=32))
      assert.equal(dims.brand, '实验室门户')
      assert.equal(await page.evaluate(()=>document.documentElement.classList.contains('pf-v5-theme-dark')),colorScheme==='dark')
    }
    for (const [w,scheme] of [[1360,'light'], [390,'dark'], [320,'light'], [800,'dark']]) {
      await verify('login', w, scheme)
    }
    await page.locator('#username').waitFor()
    await page.locator('#password').waitFor()
    await page.locator('#kc-login').waitFor()
    const eye = page.locator('button[data-password-toggle]')
    await eye.click()
    assert.equal(await page.locator('#password').getAttribute('type'),'text')
    await eye.press('Enter')
    assert.equal(await page.locator('#password').getAttribute('type'),'password')
    await page.locator('a[href*="reset-credentials"]').first().click()
    await page.locator('#username').waitFor()
    await page.getByText('联系管理员重置密码', {exact:true}).waitFor()
    assert((await page.locator('body').innerText()).includes('实验室暂未开通邮件重置'))
    for (const [w,scheme] of [[1360,'dark'], [320,'light']]) await verify('reset',w,scheme)
    const langs = page.locator('#login-select-toggle')
    const lang = await langs.evaluate(el=>Array.from(el.options).findIndex(
      opt=>new URL(opt.value,location.href).searchParams.get('kc_locale')==='en'))
    assert(lang>=0)
    await langs.selectOption({index:lang})
    await page.getByText('Contact your lab admin', {exact:true}).waitFor()
    assert((await page.locator('body').innerText()).includes('Email reset is unavailable'))
    await verify('reset-en',320,'light')
    await page.getByRole('link',{name:/back to login/i}).click()
    await page.locator('#kc-login').waitFor()
    assert.equal(await page.locator('a[href*="reset-credentials"]').first().innerText(),'Forgot password? Ask an admin')
    await verify('login-en',320,'dark')
    console.log('PASS keyboard, password visibility, language, recovery and return. No form sent.')
  } finally { await browser.close() }
}
render().catch(e=>{console.error(e.name,e.stack?.match(/view\.cjs:(\d+)/)?.[1]);process.exitCode=1})
