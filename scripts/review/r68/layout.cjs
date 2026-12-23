// Isolated visual regression checks after the live QA grant has been retired.
// There is no real identity or backend. Every browser request is answered locally.
const assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path')
const root=path.resolve(__dirname,'../../..')
const bundle=fs.realpathSync(process.argv[2])
const out=bundle.startsWith(root+'/target/r69/')?root+'/target/r69':root+'/target/r68'
const load=require('node:module').createRequire(root+'/target/sso-browser.VJsZ5H3b/package.json')
const { chromium }=load('playwright-core'), chrome=load('@sparticuz/chromium')
const me=require('../../../web/lab-portal/src/fixtures/me/me-basic.json')
const host='https://portal.invalid', subject_id=me.subject.coder_user_id, pool='gpu-standard'
const now=Date.parse('2026-12-24T02:10:00Z')
const spec={gpu_standard:1,gpu_premium:0,cpu_millicores:0,memory_bytes:0}
const grant={subject_id,id:'active-grant',request_id:'one',state:'ACTIVE',uses_consumed:0,remaining_cards:1,
  valid_from:new Date(now-10*60000).toISOString(),valid_until:new Date(now+50*60000).toISOString(),
  spec:{pool,gpu_tier:'standard',gpu_scope:'tier_extra',max_concurrent:1,max_uses:9999,max_spec:spec}}
const next={...grant,id:'tomorrow',state:'SCHEDULED',request_id:null,
  valid_from:new Date(now+10*3600000).toISOString(),valid_until:new Date(now+25*3600000).toISOString()}
const fixtures={
  '/me':{...me,grants:[grant],csrf_token:'local'},
  '/me/grants':{items:[grant,next]},
  '/gpu-types':{items:[]},
  '/requests/one':{id:'one',subject_id,pool,spec,reason:'图像分类实验',status:'APPROVED',grant_id:grant.id,gpu_scope:'tier_extra',
    created_at:grant.valid_from,updated_at:grant.valid_from,duration_seconds:3600},
  '/training/capabilities':{enabled:true,max_minutes:1440,max_active:1,gpu_count:1,gpu_type:'tesla-t4-16gb'},
}
async function test(){
  process.umask(0o077)
  assert(bundle.startsWith(out+'/'))
  const browser=await chromium.launch({executablePath:await chrome.executablePath(),
    env:{...process.env,FONTCONFIG_PATH:root+'/target/review-fonts'},
    args:['--no-proxy-server',...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
  try {
    const ctx=await browser.newContext({serviceWorkers:'block',reducedMotion:'reduce',locale:'zh-CN',timezoneId:'Asia/Shanghai'})
    await ctx.route('**/*',route=>{
      const request=route.request(),u=new URL(request.url())
      if(u.origin!==host||request.method()!=='GET')return route.abort()
      if(request.resourceType()==='document')return route.fulfill({path:path.join(bundle,'index.html')})
      if(/^\/lab\/assets\/[\w-]+\.(js|css|svg|woff2)$/.test(u.pathname))return route.fulfill({path:path.join(bundle,u.pathname.slice(5))})
      const url=u.pathname.replace(/^\/api\/v2\/lab\/platform/,'')
      return Object.hasOwn(fixtures,url)?route.fulfill({json:fixtures[url]}):route.abort()
    })
    const p=await ctx.newPage()
    await p.clock.setFixedTime(new Date(now))
    p.setDefaultTimeout(6000)
    for(const [label,part] of [['grant','grants'],['detail','requests/one']]) {
      await p.goto(host+'/lab/'+part)
      const start=p.getByRole('link',{name:'新建 GPU 任务'})
      await start.waitFor()
      assert.equal(await start.count(),1)
      for(const width of [320,390,760,820,1101,1360]){
        await p.setViewportSize({width,height:840})
        await p.waitForTimeout(145)
        assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
        const a=await start.boundingBox()
        if(label==='grant') {
          const b=await p.getByRole('link',{name:'创建工作区'}).boundingBox()
          assert(Math.abs(a.y-b.y)<2)
          assert(a.x+a.width < b.x)
          if(width<=760) assert(a.height>=40 && b.height>=40)
        } else {
          const meta=await p.locator('.activity-detail dl:visible').last().boundingBox()
          assert(a.y-meta.y-meta.height>=15)
        }
        if([320,1360].includes(width))await p.screenshot({path:path.join(out,'sample-'+label+'-'+width+'.png')})
      }
      console.log('PASS isolated',label,'at 6 widths')
    }
    await p.goto(host+'/lab/requests/new?pool=gpu-standard&for=training&hours=2')
    await p.getByRole('heading',{name:'已有标准 GPU 额度'}).waitFor()
    assert.equal(await p.getByRole('button',{name:'提交申请'}).count(),0)
    assert.equal(await p.getByRole('link',{name:'新建 GPU 任务'}).getAttribute('href'),'/lab/training/new')
    console.log('PASS isolated redirect from the previous application')
  }finally{await browser.close()}
}
test().catch(e=>{console.error(e.name,e.stack?.match(/layout\.cjs:(\d+)/)?.[1]);process.exitCode=1})
