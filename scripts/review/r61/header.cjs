const fs = require('node:fs')
const assert = require('node:assert/strict')
const load = require('node:module').createRequire(process.cwd()+'/target/sso-browser.VJsZ5H3b/package.json')
const {chromium} = load('playwright-core'), chrome = load('@sparticuz/chromium')
const {base,cookies,role,smoke} = JSON.parse(fs.readFileSync(0,'utf8'))
const local = role === 'isolated'
const portal = 'https://coder.lab.apple1ab.site/lab/'
const appDir = 'deploy/platform/nextcloud/portal_link'
const widths = smoke ? [1360,390,320] : [1360,1100,1024,1023,920,800,768,736,735,700,660,640,620,601,600,580,540,500,499,480,400,390,380,375,360,320]
const url = (part) => base+(local?'/index.php':'')+part
const returnPaths = new Set([url('/apps/portal_link/'),base+'/index.php/apps/portal_link/'])
const pages = {files:'/apps/files/files', library:'/apps/lab_library/datasets'}
if(!local) pages.papers='/apps/lab_papers/'
async function run(){
  if (local) assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/)
  else assert.equal(base,'https://cloud.lab.apple1ab.site')
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!/(all|https?)_proxy$/i.test(k))),
      FONTCONFIG_PATH:process.cwd()+'/target/review-fonts'},
    args:['--disable-http2','--host-resolver-rules=MAP cloud.lab.apple1ab.site 192.168.1.206','--no-proxy-server','--disable-quic',
      ...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  try {
    const ctx=await browser.newContext({serviceWorkers:'block',locale:'zh-CN',reducedMotion:'reduce'})
    const errors=[],checks=[],assets=new Set(['js/r61/header.js','css/r61/header.css'])
    let destination=null
    await ctx.route('**/*',async route=>{
      const r=route.request(),u=new URL(r.url())
      if(returnPaths.has(r.url()) && r.method()==='GET' && r.isNavigationRequest()){
        destination=r.url()
        if(r.headers().referer) errors.push('unexpected referrer')
        // Check the actual first hop without following it into another login.
        const hop=await route.fetch({maxRedirects:0})
        if(hop.status()!==303 || hop.headers().location!==portal)errors.push(['unexpected portal redirect',hop.status()])
        await hop.dispose()
        return route.fulfill({contentType:'text/plain',body:'done'})
      }
      if(u.origin!==base||!['GET','HEAD','PROPFIND','REPORT'].includes(r.method()))return route.abort()
      return route.continue()
    })
    const page=await ctx.newPage()
    page.setDefaultTimeout(14000)
    if(local) {
      await page.goto(url('/login'),{waitUntil:'domcontentloaded'})
      assert.equal(await page.locator('#lab-portal-return,script[src*="portal_link"],link[href*="portal_link"]').count(),0)
    }
    await ctx.addCookies(cookies)
    page.on('pageerror',err=>errors.push(err.name))
    page.on('response',res=>{
      const asset=new URL(res.url()).pathname.split('/portal_link/')[1]
      if(!assets.has(asset)||res.status()!==200)return
      checks.push(res.body().then(buf=>{
        if(!fs.readFileSync(appDir+'/'+asset).equals(buf))errors.push('digest '+asset)
        assets.delete(asset)
      }).catch(()=>errors.push('asset '+asset)))
    })
    let n=0
    for(const [key,route] of Object.entries(pages)){
      await page.setViewportSize({width:1360,height:840})
      const response=await page.goto(url(route),{waitUntil:'domcontentloaded'})
      assert.equal(response.status(),200)
      const link=page.getByRole('link',{name:'实验室门户（新标签页）',exact:true})
      await link.waitFor()
      assert.equal(await link.count(),1)
      assert.equal(await link.getAttribute('rel'),'noopener noreferrer')
      assert.equal(await link.getAttribute('target'),'_blank')
      const href=await link.evaluate(el=>el.href)
      assert(returnPaths.has(href))
      await page.evaluate(()=>document.fonts.ready)
      await page.waitForTimeout(650)
      for(const width of widths){
        await page.setViewportSize({width,height:840})
        await page.waitForTimeout(260)
        const metrics=await link.evaluate(el=>{
          const box=el.getBoundingClientRect(), overlap=[]
          const header=document.querySelector('#header')
          for(const other of header.querySelectorAll('input,button,a,[role="button"]')){
            if(el===other || el.contains(other) || !other.getClientRects().length)continue
            const b=other.getBoundingClientRect()
            if(b.width>1&&b.height>1&&Math.min(b.right,box.right)-Math.max(b.left,box.left)>1&&
              Math.min(b.bottom,box.bottom)-Math.max(b.top,box.top)>1)overlap.push(other.tagName+':'+other.id)
          }
          return {visible:el.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2)),
            size:[Math.round(box.width),Math.round(box.height)],overlap,overflow:header.scrollWidth-innerWidth,
            end:Math.ceil(document.querySelector('#user-menu').getBoundingClientRect().right)-innerWidth,
            color:getComputedStyle(el).color}
        })
        if(!metrics.visible || metrics.size.some(x=>x<38) || metrics.overlap.length || metrics.overflow>1 || metrics.end>1)
          errors.push([key,width,metrics])
        if(!smoke && (local || (role==='qa'&&key!=='files')) && [1360,1024,800,640,601,390,320].includes(width)){
          await page.locator('#header').screenshot({path:'target/r61/'+role+'-'+key+'-'+width+'.png'})
        }
        n++
      }
      await link.focus()
      assert(await link.evaluate(el=>el===document.activeElement))
      destination=null
      const [next]=await Promise.all([ctx.waitForEvent('page'),link.press('Enter')])
      await next.waitForLoadState('domcontentloaded')
      assert.equal(destination,href)
      assert.equal(next.url(),href)
      assert(await next.evaluate(()=>!window.opener))
      await next.close()
      assert(await link.isVisible())
      console.log('PASS',role,key,'keyboard, 303, new tab and original page')
    }
    await Promise.all(checks)
    assert.equal(assets.size,0)
    if(errors.length) console.log('layout/errors',JSON.stringify(errors.slice(0,9)))
    assert.equal(errors.length,0)
    console.log('PASS',role,n,'header layouts, correct assets, no overlap or overflow')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e.name,e.message.slice(0,120),String(e.stack).split('\n').find(s=>s.includes('header.cjs:')));process.exitCode=1})
