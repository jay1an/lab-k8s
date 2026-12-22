const load=require('node:module').createRequire(process.cwd()+'/target/sso-browser.VJsZ5H3b/package.json')
const {chromium}=load('playwright-core'),chrome=load('@sparticuz/chromium')
const fs=require('node:fs'),assert=require('node:assert/strict')
const {cookies,items}=JSON.parse(fs.readFileSync(0,'utf8'))
const host='https://coder.lab.apple1ab.site'
const preview=process.argv.includes('--preview')
async function run(){
 const browser=await chromium.launch({executablePath:await chrome.executablePath(),env:Object.fromEntries(Object.entries(process.env).filter(([k])=> !/(all|https?)_proxy$/i.test(k))),args:['--disable-http2','--host-resolver-rules=MAP coder.lab.apple1ab.site 192.168.1.206','--no-proxy-server','--disable-quic',...chrome.args.filter(a=>!/insecure|disable-web-security|ignore-certificate/.test(a))]})
 try{
 const ctx=await browser.newContext({serviceWorkers:'block'})
 await ctx.addCookies(cookies)
 await ctx.route('**/*',route=>{
  const u=new URL(route.request().url())
  if(u.origin!==host)return route.abort()
  if(preview){
   if(u.pathname==='/api/v2/lab/platform/workspace-images')return route.fulfill({json:{items}})
   if(u.pathname==='/lab/workspaces/new')return route.fulfill({path:'target/r55-merged/web/lab-portal/dist/index.html'})
   if(/^\/lab\/assets\/index-[\w-]+\.(js|css)$/.test(u.pathname))return route.fulfill({path:'target/r55-merged/web/lab-portal/dist/'+u.pathname.slice(5)})
  }
  return route.continue()
 })
 const page=await ctx.newPage()
 page.setDefaultTimeout(15000)
 await page.goto(host+'/lab/workspaces/new?pool=cpu')
 const sel=page.getByRole('combobox')
 await sel.waitFor()
 for(const item of items.filter(x=>x.pool==='cpu')){
   await sel.selectOption({label:item.label})
   const href=await page.getByRole('link',{name:'在 Coder 中创建'}).getAttribute('href')
   const u=new URL(href,host)
   assert.equal(u.pathname,'/templates/lab-cpu-small/workspace')
   assert.equal(u.searchParams.get('param.environment'),item.environment)
   const coder=await ctx.newPage()
   await coder.goto(u.href)
   const selected=coder.locator('input[value="'+item.environment+'"]')
   await selected.waitFor({state:'attached'})
   assert.equal(await selected.isChecked(),true)
   console.log('PASS Coder selection',item.environment)
   if (process.argv.includes('--trial') && item.environment==='cpu-vscode-web-v4-145-2'){
     const fields=coder.locator('input:not([type=radio]):not([type=hidden])')
     assert.equal(await fields.count(),3)
     await fields.nth(0).fill('r55-vscode-check')
     await fields.nth(1).fill('1')
     await fields.nth(2).fill('2')
     assert(await selected.isChecked())
     const response=coder.waitForResponse(r=>r.request().method()==='POST' && new URL(r.url()).pathname.endsWith('/workspaces'))
     await coder.locator('button[type=submit]').click()
     assert.equal((await response).status(),201)
     console.log('Created R44 trial')
   }
   await coder.close()
 }
 if(process.argv.includes('--request-form')){
   let sent
   await ctx.route('**/api/v2/lab/platform/image-requests*',route=>{
     if(route.request().method()==='GET')return route.fallback()
     sent=route.request().postDataJSON()
     return route.abort()
   })
   await page.goto(host+'/lab/environments/request')
   const submit=page.getByRole('button',{name:'提交需求'})
   await submit.waitFor()
   assert.equal(await page.locator('input[type=file]').count(),0)
   await page.getByRole('textbox').nth(0).fill('R56')
   await page.getByRole('textbox').nth(1).fill('numpy==1.26.4')
   await submit.click()
   console.log('Empty base',await page.locator('.field-error').innerText())
   assert(!sent)
   await page.getByRole('textbox').nth(2).fill('CPU 通用')
   const post=page.waitForRequest(r=>r.method()==='POST' && new URL(r.url()).pathname.endsWith('/image-requests'))
   await submit.click()
   await post
   await page.waitForTimeout(200)
   console.log('Intercepted locally',JSON.stringify(sent.packages))
 }
 if(process.argv.includes('--gpu')){
   assert(!process.argv.includes('--trial'))
   await page.goto(host+'/lab/workspaces/new?pool=gpu-standard')
   const model=page.locator('option[value="tesla-t4-16gb"]')
   await model.waitFor({state:'attached'})
   assert.equal(await model.isDisabled(),false)
   await sel.nth(0).selectOption('tesla-t4-16gb')
   await sel.nth(1).selectOption({label:'GPU · PyTorch'})
   const link=page.getByRole('link',{name:'在 Coder 中创建'})
   if(await link.count()){
     const url=new URL(await link.getAttribute('href'),host)
     assert.equal(url.pathname,'/templates/lab-gpu-t4/workspace')
     assert.equal(url.searchParams.get('param.environment'),'gpu-t4-pytorch-r33')
     assert.equal(url.searchParams.get('param.gpu_count'),'1')
     assert.equal(url.searchParams.get('param.gpu_type_id'),'tesla-t4-16gb')
     console.log('PASS T4 PyTorch creation link')
   }else{
     assert(!process.argv.includes('--require-link'),'missing authorized creation link')
     assert(await page.getByRole('button',{name:'在 Coder 中创建'}).isDisabled())
     assert(await page.getByText(/尚未获得该等级授权|授权已到期|授权尚未生效|没有剩余卡额度/).count())
     console.log('PASS T4 PyTorch selection, grant or quota required')
   }
 }
 }finally{await browser.close()}
}
run().catch(err=>{console.error(err.name,err.message.slice(0,160));process.exitCode=1})
