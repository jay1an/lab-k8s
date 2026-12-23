const load = require('node:module').createRequire(process.cwd()+'/target/sso-browser.VJsZ5H3b/package.json')
const {chromium} = load('playwright-core'), chrome = load('@sparticuz/chromium')
const fs = require('node:fs'), assert = require('node:assert/strict')
const {cookies,preview,version,image,label,name}=JSON.parse(fs.readFileSync(0,'utf8'))
const host='https://coder.lab.apple1ab.site'
async function run(){
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),...(fs.existsSync('target/review-fonts/fonts.conf') ? {FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'} : {})},
    args:['--disable-http2','--host-resolver-rules=MAP coder.lab.apple1ab.site 192.168.1.206','--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  try {
    const ctx=await browser.newContext({serviceWorkers:'block',locale:'zh-CN'})
    await ctx.addCookies(cookies)
    await ctx.route('**/*',route=>{
      const u=new URL(route.request().url())
      if(u.origin!==host)return route.abort()
      if(preview) {
        if (u.pathname==='/lab/environments') return route.fulfill({path:preview+'/index.html'})
        if(/^\/lab\/assets\/index-[\w-]+\.(js|css)$/.test(u.pathname))return route.fulfill({path:preview+'/'+u.pathname.slice(5)})
      }
      return route.continue()
    })
    const page=await ctx.newPage()
    page.setDefaultTimeout(15000)
    await page.goto(host+'/lab/environments')
    const article=page.getByRole('article').filter({has:page.getByRole('heading',{name:label,exact:true})})
    const start=article.getByRole('link',{name:'创建工作区'})
    await start.waitFor()
    assert.equal(await page.getByRole('button',{name:'导入镜像'}).count(),0)
    for(const width of [390,1440]) {
      await page.setViewportSize({width,height:920})
      await page.screenshot({path:'target/r57-live/private-'+width+'.png',fullPage:true})
      const clipped=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)
      console.log('Catalog',width,'overflow',clipped)
      assert.equal(clipped,false)
    }
    await start.click()
    const link=page.getByRole('link',{name:'在 Coder 中创建'})
    const u=new URL(await link.getAttribute('href'),host)
    assert.equal(u.origin,host)
    assert.equal(u.pathname,'/templates/lab-cpu-small/workspace')
    assert.equal(u.searchParams.get('version'),version)
    assert.equal(u.searchParams.get('param.personal_image_id'),image)
    console.log('PASS private catalog and pinned create link')
    await link.click()
    const personal=page.locator('input[value="'+image+'"]')
    await personal.waitFor({state:'attached'})
    const submit=page.locator('button[type=submit]')
    await submit.waitFor()
    const fields=page.locator('input:not([type=radio]):not([type=hidden])')
    console.log('PASS Coder parameter and version',await fields.evaluateAll(nodes=>nodes.map(n=>[n.name,n.type,n.value.length,n.readOnly])))
    if(name){
      assert(!preview && /^r57-[a-f0-9]{10}$/.test(name))
      assert.equal(await fields.count(),5)
      assert.equal(await fields.nth(0).inputValue(),version)
      assert.equal(await fields.nth(1).inputValue(),'')
      await fields.nth(1).fill(name)
      await fields.nth(2).fill('1')
      await fields.nth(3).fill('2')
      assert.equal(await fields.nth(0).inputValue(),version)
      assert.equal(await personal.inputValue(),image)
      const response=page.waitForResponse(r=>r.request().method()==='POST' && new URL(r.url()).pathname.endsWith('/workspaces'))
      await submit.click()
      const result=await response
      assert.equal(result.status(),201)
      assert.equal((await result.json()).name,name)
      console.log('PASS browser creation',name)
    }
  } finally { await browser.close() }
}
run().catch(err=>{console.error(err.name,err.message.slice(0,135));process.exitCode=1})
