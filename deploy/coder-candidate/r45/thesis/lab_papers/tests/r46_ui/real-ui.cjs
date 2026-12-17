const {chromium}=require('playwright-core')
const chrome=require('@sparticuz/chromium')
const assert=require('assert')
const fs=require('fs')

;(async()=>{
  const base=process.env.BASE, shots=process.env.SHOTS
  const studentPass=process.env.STUDENT_PASS||'Tmp-Student1-9x'
  const teacherPass=process.env.TEACHER_PASS||'Tmp-Student2-9x'
  const adminPass=process.env.ADMIN_PASS||'R45-Library-Temp-9x'
  fs.mkdirSync(shots,{recursive:true})
  const browsers=[]
  try{
    const origin=new URL(base).origin
    async function openContext(mobile){
      const browser=await chromium.launch({executablePath:await chrome.executablePath(),args:chrome.args}); browsers.push(browser)
      const ctx=await browser.newContext({viewport: mobile?{width:390,height:844}:{width:1366,height:880},hasTouch:Boolean(mobile),isMobile:Boolean(mobile),serviceWorkers:'block'})
      await ctx.route('**/*',r=>{ const u=new URL(r.request().url()); const blocked=/\/(cron\.php|apps\/(notifications|recommendations|user_status|dashboard|settings|contactsmenu)|ocs\/v2\.php\/apps\/(notifications|recommendations|user_status)|index\.php\/contactsmenu)/.test(u.pathname); return u.origin===origin&&!blocked?r.continue():r.abort() })
      return {ctx,browser}
    }
    async function login(user, password, mobile){
      const opened=await openContext(mobile); const ctx=opened.ctx; const page=await ctx.newPage(); page.setDefaultTimeout(15000)
      await page.goto(base+'/login',{waitUntil:'domcontentloaded',timeout:30000})
      await page.locator('input[name=user]').fill(user)
      await page.locator('input[name=password]').fill(password)
      await page.locator('button[type=submit]').click()
      await page.waitForTimeout(1200)
      await page.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000})
      await page.getByRole('heading',{name:'论文归档'}).waitFor()
      await page.getByRole('button',{name:'我的论文'}).waitFor()
      return {ctx,page,browser:opened.browser}
    }
    async function createPaper(page,title,missing){
      await page.getByRole('button',{name:'新建论文'}).click()
      await page.locator('dialog textarea[name=title]').fill(title)
      const advisor=page.locator('dialog select[name=advisorUid]'); await advisor.waitFor(); await advisor.selectOption({index:0})
      await page.locator('dialog textarea[name=missingReasons]').fill(missing)
      await page.locator('dialog textarea[name=notes]').fill('备注：'+title+' 上传与刷新时保留')
      await page.locator('dialog button[type=submit]').click()
      await page.locator('.lp-item').first().waitFor()
      await openPaper(page,title)
      await page.locator('.lp-detail h2',{hasText:title}).waitFor()
    }
    async function uploadViaButton(page, name, content){
      const [chooser]=await Promise.all([
        page.waitForEvent('filechooser'),
        page.getByRole('button',{name:'添加文件'}).click(),
      ])
      await chooser.setFiles({name,mimeType:'text/plain',buffer:Buffer.from(content)})
      await page.locator('.lp-uploads li',{hasText:name}).filter({hasText:'上传完成'}).waitFor()
    }
    async function openPaper(page,title,touch){ await page.getByText(title,{exact:true}).first().waitFor(); await page.locator('.lp-item').first().waitFor(); const titles=await page.locator('.lp-item-title').allTextContents(); const index=titles.indexOf(title); assert(index>=0,'paper not found: '+title); const item=page.locator('.lp-item').nth(index); if(touch) await item.tap(); else await item.click(); }
    async function startUpload(page,name,content){
      const [chooser]=await Promise.all([
        page.waitForEvent('filechooser'),
        page.getByRole('button',{name:'添加文件'}).click(),
      ])
      await chooser.setFiles({name,mimeType:'text/plain',buffer:Buffer.from(content)})
    }
    async function importDavMaybe(page,source,name){
      await page.getByRole('button',{name:'从个人文件/公共库选择'}).click()
      if(source!=='personal') await page.locator('dialog select').first().selectOption(source)
      const row=page.locator('.lp-dav-list li',{hasText:name})
      await row.waitFor({timeout:8000}).catch(()=>{})
      const found=await row.count()
      if(found){ await row.getByRole('button',{name:'导入'}).click(); await page.getByRole('button',{name:'关闭'}).click(); await page.locator('.lp-files li',{hasText:name}).first().waitFor(); return true }
      await page.getByRole('button',{name:'关闭'}).click(); return false
    }
    async function waitChip(page,needle){ const ok=t=>Array.isArray(needle)?needle.some(n=>t.includes(n)):(typeof needle==='string'?t.includes(needle):needle.test(t)); for(let i=0;i<40;i++){ const texts=await page.locator('.lp-chip-state').allTextContents(); if(texts.some(ok)) return; await page.waitForTimeout(500); } throw new Error('chip not reached: '+needle+' texts='+JSON.stringify(await page.locator('.lp-chip-state').allTextContents())) }
    async function portalMenu(page){
      await page.getByRole('button',{name:'Open apps menu'}).click()
      const link=page.getByText('返回实验室门户',{exact:true}); await link.waitFor()
      const [response]=await Promise.all([
        page.waitForResponse(r=>r.url().endsWith('/index.php/apps/portal_link/')),
        link.click(),
      ])
      assert.equal(response.status(),303,'portal menu click status')
      assert.equal(response.headers()['location'],'https://coder.lab.apple1ab.site/lab/','portal menu target')
    }

    // Desktop: student draft, unsaved notes survive upload, submit.
    const student=await login('student1',studentPass,false); const sp=student.page
    await portalMenu(sp)
    await sp.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000})
    await sp.getByRole('button',{name:'我的论文'}).waitFor()
    await sp.getByRole('heading',{name:'论文归档'}).waitFor()
    await createPaper(sp,'Desktop QA 论文','数据：理论研究无数据\n代码：仅理论证明')
    await sp.locator('textarea[name=notes]').fill('上传中备注不会丢')
    await sp.locator('textarea[name=notes]').focus()
    await uploadViaButton(sp,'desktop-qa.txt','desktop-qa')
    assert.equal(await sp.locator('textarea[name=notes]').inputValue(),'上传中备注不会丢','notes lost after upload')
    await sp.screenshot({path:shots+'/desktop-draft.png'})
    await sp.getByRole('button',{name:'提交审核'}).click()
    await waitChip(sp,'待导师审核')
    assert.equal(await sp.getByRole('button',{name:'添加文件'}).count(),0,'student review must be read-only')

    // Teacher: review list, materials, specific return reason.
    const teacher=await login('student2',teacherPass,false); const tp=teacher.page
    await tp.getByRole('button',{name:'待我审核'}).waitFor()
    assert.equal(await tp.getByRole('button',{name:'档案库'}).count(),0,'teacher must not see archive tab')
    await openPaper(tp,'Desktop QA 论文')
    await tp.getByRole('button',{name:'退回意见'}).waitFor()
    assert.equal(await tp.getByRole('button',{name:'添加文件'}).count(),0,'teacher review must be read-only')
    assert.equal(await tp.getByRole('button',{name:'重命名'}).count(),0,'teacher review must not offer rename')
    assert.equal(await tp.getByRole('button',{name:'删除'}).count(),0,'teacher review must not offer delete')
    assert.ok(await tp.getByRole('button',{name:'预览'}).count()>0,'teacher preview missing')
    await tp.getByText('缺项说明：数据：理论研究无数据；代码：仅理论证明').waitFor()
    await tp.screenshot({path:shots+'/desktop-review.png'})
    await tp.getByRole('button',{name:'退回意见'}).click()
    await tp.locator('dialog textarea[name=reason]').fill('请补充图 3 对应的原始实验数据。')
    await tp.locator('dialog button[type=submit]').click()
    await tp.locator('#lab-papers-dialog').waitFor({state:'detached'})
    await teacher.browser.close()

    // Student reloads, reads original return reason, supplements and resubmits.
    await sp.reload({waitUntil:'domcontentloaded'})
    await sp.getByRole('button',{name:'我的论文'}).waitFor()
    await openPaper(sp,'Desktop QA 论文')
    await sp.getByText('导师退回，请补交后再提交').waitFor()
    assert.equal(await sp.getByText('请补充图 3 对应的原始实验数据。',{exact:true}).count(),1,'return reason not shown verbatim')
    assert.equal(await sp.getByText(/\[object Object\]/).count(),0,'object rendered in history')
    const hist=await sp.locator('.lp-history').innerText(); assert(hist.includes('退回'),'return history missing'); assert(!hist.includes('[object Object]'),'history object'); assert(hist.includes('创建')||hist.includes('提交审核'),'history actions not localized')
    assert.equal(await sp.getByText('补交并重新提交').count(),1,'clear supplement action missing')
    await sp.screenshot({path:shots+'/desktop-returned.png'})
    await uploadViaButton(sp,'returned-data.txt','returned-data')
    await sp.getByRole('button',{name:'补交并重新提交'}).click()
    await waitChip(sp,'待导师审核')
    assert.equal(await sp.getByText('导师退回，请补交后再提交').count(),0,'old return reason must not persist after resubmit')
    await student.browser.close()

    // Teacher confirms (fresh login avoids stale session state).
    const teacher2=await login('student2',teacherPass,false); const tp2=teacher2.page
    await tp2.getByRole('button',{name:'待我审核'}).waitFor()
    await tp2.waitForTimeout(1000)
    await openPaper(tp2,'Desktop QA 论文')
    await tp2.getByRole('button',{name:'确认通过'}).click()
    await waitChip(tp2,['审核通过，待接收','已归档'])
    assert.equal(await tp2.getByRole('button',{name:'添加文件'}).count(),0,'queued/archived must be read-only')
    assert.equal(await tp2.locator('.lp-chip-backup',{hasText:'独立备份未验证'}).count(),1,'backup unverified status missing')
    await teacher2.browser.close()

    // Student search continuous typing and Chinese input (fresh login).
    const student2=await login('student1',studentPass,false); const sp2=student2.page
    await sp2.waitForTimeout(1500)
    const search=sp2.locator('#lp-search'); await search.waitFor()
    await search.click(); await search.pressSequentially('abc')
    assert.equal(await search.inputValue(),'abc','continuous search input lost characters')
    assert.equal(await sp2.locator('.lp-item').count(),0,'abc should not match')
    await search.fill('论文')
    assert.equal(await search.inputValue(),'论文','Chinese search input failed')
    await sp2.locator('.lp-item').first().waitFor()
    await student2.browser.close()

    // Admin export via real download link.
    const admin=await login('admin',adminPass,false); const ap=admin.page
    await ap.getByRole('button',{name:'导出台账'}).click()
    const dl=ap.getByRole('link',{name:'下载导出文件'}); await dl.waitFor()
    assert.ok((await dl.getAttribute('href')).startsWith('/'),'export link must be same-origin')
    const [download]=await Promise.all([ap.waitForEvent('download'),dl.click()])
    const path=await download.path(); assert(path&&fs.statSync(path).size>0,'admin export download empty')
    console.log('desktop student/teacher/admin flow PASS')

    // Mobile: new paper, upload, submit, direct detail and back.
    const mobile=await login('student1',studentPass,true); const mp=mobile.page
    await mp.getByRole('button',{name:'新建论文'}).tap()
    await mp.locator('dialog textarea[name=title]').fill('Mobile QA 论文')
    const madvisor=mp.locator('dialog select[name=advisorUid]'); await madvisor.waitFor(); await madvisor.selectOption({index:0})
    await mp.locator('dialog textarea[name=missingReasons]').fill('数据：理论研究无数据\n代码：仅理论证明')
    await mp.locator('dialog textarea[name=notes]').fill('手机端备注保留')
    await mp.locator('dialog button[type=submit]').tap()
    await openPaper(mp,'Mobile QA 论文',true)
    await mp.locator('.lp-detail h2',{hasText:'Mobile QA 论文'}).waitFor()
    assert.equal(await mp.locator('.lp-list-pane').isVisible(),false,'mobile detail did not replace list')
    const back=mp.getByRole('button',{name:/返回论文列表/}); await back.waitFor(); await back.tap()
    assert.equal(await mp.locator('.lp-list-pane').isVisible(),true,'mobile back did not restore list')
    await openPaper(mp,'Mobile QA 论文',true)
    await uploadViaButton(mp,'mobile-qa.txt','mobile-qa')
    assert.equal(await mp.locator('textarea[name=notes]').inputValue(),'手机端备注保留','mobile notes lost after upload')
    await mp.getByRole('button',{name:'提交审核'}).tap()
    await waitChip(mp,'待导师审核')
    assert.ok((await mp.locator('.lp-chip-state').first().textContent()).includes('待导师审核'),'mobile submit did not reach review')
    const mobileHint=await mp.locator('.lp-next').innerText(); assert(mobileHint.includes('等待导师审核'),'mobile result hint missing'); assert(!/新建|创建草稿|重新创建/.test(mobileHint),'mobile review hint still asks for draft')
    await mp.screenshot({path:shots+'/mobile-review.png'})
    await mp.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000})
    await mp.getByRole('button',{name:'我的论文'}).waitFor()
    await portalMenu(mp)
    console.log('mobile create/upload/submit/detail/back/portal PASS')
    // Queue regression: two drafts, one failed init, switch isolation, retry, abandon, slow batch.
    const qs=await login('student1',studentPass,false); const qp=qs.page
    await qs.ctx.route('**/files/init', route => { const body=route.request().postData()||''; if(abortInitName && body.includes(abortInitName)){ const gone=abortInitName; abortInitName=''; route.abort('failed'); } else route.continue(); })
    let abortInitName='', slowChunks=false, abortChunkOnce=false, completeLostOnce=false
    await qs.ctx.route('**/files/chunk*', async route => { if(abortChunkOnce){ abortChunkOnce=false; route.abort('failed'); return; } if(slowChunks) await new Promise(r=>setTimeout(r,1800)); await route.continue(); })
    await qs.ctx.route('**/files/complete', async route => { if(completeLostOnce){ completeLostOnce=false; await route.fetch(); await route.abort('failed'); return; } await route.continue(); })
    await createPaper(qp,'Queue A 论文','数据：理论研究无数据\n代码：仅理论证明')
    await uploadViaButton(qp,'Queue A 材料.txt','queue-a-material')
    abortInitName='Queue A 失败附件.txt'
    await startUpload(qp,'Queue A 失败附件.txt','queue-a-failed')
    const failedRow=qp.locator('.lp-uploads li',{hasText:'Queue A 失败附件.txt'}); await failedRow.filter({hasText:'上传失败'}).waitFor()
    await qp.getByRole('button',{name:'提交审核'}).click()
    await qp.getByText(/还有 1 个文件未完成上传/).first().waitFor()
    assert.equal((await qp.locator('.lp-chip-state').first().textContent()).includes('草稿'),true,'pending upload must block submit')
    // Reload A: the unfinished record must survive, still block submit, and guide file reselection.
    await qp.reload({waitUntil:'domcontentloaded'})
    await qp.getByRole('button',{name:'我的论文'}).waitFor()
    await openPaper(qp,'Queue A 论文')
    await qp.locator('.lp-uploads li',{hasText:'Queue A 失败附件.txt'}).filter({hasText:'待恢复'}).waitFor()
    await qp.getByRole('button',{name:'提交审核'}).click()
    await qp.getByText(/未完成上传/).first().waitFor()
    assert.equal((await qp.locator('.lp-chip-state').first().textContent()).includes('草稿'),true,'reloaded pending upload must block submit')
    await qp.screenshot({path:shots+'/desktop-reload-pending.png'})
    console.log('reload pending reminder PASS')
    const qt=await login('student2',teacherPass,false); const qtp=qt.page
    await qtp.getByRole('button',{name:'待我审核'}).waitFor(); await qtp.waitForTimeout(800)
    assert.equal(await qtp.getByText('Queue A 论文',{exact:true}).count(),0,'teacher must not see failed draft')
    await qt.browser.close()

    // B must not inherit A's failed item, and can run its own operations.
    await createPaper(qp,'Queue B 论文','')
    assert.equal(await qp.locator('.lp-uploads li',{hasText:'Queue A 失败附件.txt'}).count(),0,'A queue leaked into B')
    const personal=await importDavMaybe(qp,'personal','import-personal.txt')
    const publicFile=await importDavMaybe(qp,'datasets','existing.txt')
    assert.ok(publicFile,'public DAV import failed')
    if(personal) console.log('personal DAV import PASS')
    abortChunkOnce=true
    await startUpload(qp,'Queue B 中断分片.txt','queue-b-chunk')
    const chunkRow=qp.locator('.lp-uploads li',{hasText:'Queue B 中断分片.txt'}); await chunkRow.filter({hasText:'上传失败'}).waitFor()
    assert.ok((await chunkRow.innerText()).includes('已登记服务端'),'chunk failure should be registered')
    await qp.reload({waitUntil:'domcontentloaded'})
    await qp.getByRole('button',{name:'我的论文'}).waitFor()
    await openPaper(qp,'Queue B 论文')
    const restoreChunk=qp.locator('.lp-uploads li',{hasText:'Queue B 中断分片.txt'}); await restoreChunk.filter({hasText:'待恢复'}).waitFor()
    const [chunkChooser]=await Promise.all([qp.waitForEvent('filechooser'),restoreChunk.getByRole('button',{name:'重新选择文件'}).click()])
    await chunkChooser.setFiles({name:'Queue B 中断分片.txt',mimeType:'text/plain',buffer:Buffer.from('queue-b-chunk')})
    await restoreChunk.filter({hasText:'上传完成'}).waitFor()
    await qp.screenshot({path:shots+'/desktop-chunk-resume.png'})
    console.log('chunk resume after reload PASS')
    completeLostOnce=true
    await uploadViaButton(qp,'Queue B 响应丢失.txt','queue-b-lost')
    assert.equal(await qp.locator('.lp-files li',{hasText:'Queue B 响应丢失.txt'}).count(),1,'complete response loss must not duplicate')
    console.log('complete response loss PASS')
    abortInitName='Queue B 放弃.txt'
    await startUpload(qp,'Queue B 放弃.txt','queue-b-abandon')
    const abandonRow=qp.locator('.lp-uploads li',{hasText:'Queue B 放弃.txt'}); await abandonRow.filter({hasText:'上传失败'}).waitFor()
    qp.once('dialog',d=>d.accept())
    await abandonRow.getByRole('button',{name:'放弃'}).click()
    assert.equal(await qp.locator('.lp-uploads li',{hasText:'Queue B 放弃.txt'}).count(),0,'abandoned upload still visible')
    slowChunks=true
    await startUpload(qp,'Queue B 慢附件.txt','queue-b-slow')
    await qp.locator('.lp-uploads li',{hasText:'Queue B 慢附件.txt'}).waitFor()
    await qp.getByRole('button',{name:'提交审核'}).click()
    await qp.getByText(/未完成上传/).first().waitFor()
    await qp.locator('.lp-uploads li',{hasText:'Queue B 慢附件.txt'}).filter({hasText:'上传完成'}).waitFor()
    slowChunks=false
    const revText=await qp.locator('.lp-detail .lp-meta').first().innerText(); const revBefore=Number((revText.match(/修订 (\d+)/)||[])[1]||0)
    await qp.getByRole('button',{name:'提交审核'}).click()
    await qp.getByText(/缺少科研数据须说明原因/).first().waitFor()
    await qp.locator('textarea[name=missingReasons]').fill('数据：理论研究无数据\n代码：仅理论证明')
    await qp.getByRole('button',{name:'提交审核'}).click()
    await waitChip(qp,'待导师审核')
    const revAfterText=await qp.locator('.lp-detail .lp-meta').first().innerText(); const revAfter=Number((revAfterText.match(/修订 (\d+)/)||[])[1]||0)
    assert(revAfter>revBefore,'revision did not advance after missing-reasons save/submit')
    const slowRow=qp.locator('.lp-files li',{hasText:'Queue B 慢附件.txt'}).first()
    const fileLink=slowRow.getByRole('link',{name:'下载'}); const href=await fileLink.getAttribute('href')
    assert.ok(href.startsWith('/'),'file download must be same-origin')
    const [fileDownload]=await Promise.all([qp.waitForEvent('download'),fileLink.click()])
    const bytes=fs.readFileSync(await fileDownload.path()); assert.equal(bytes.toString(),'queue-b-slow','downloaded content mismatch')

    // Return to A, reselect after reload, then submit; teacher sees both attachments.
    await openPaper(qp,'Queue A 论文')
    const restoreA=qp.locator('.lp-uploads li',{hasText:'Queue A 失败附件.txt'})
    const [aChooser]=await Promise.all([qp.waitForEvent('filechooser'),restoreA.getByRole('button',{name:'重新选择文件'}).click()])
    await aChooser.setFiles({name:'Queue A 失败附件.txt',mimeType:'text/plain',buffer:Buffer.from('queue-a-failed')})
    await restoreA.filter({hasText:'上传完成'}).waitFor()
    await qp.getByRole('button',{name:'提交审核'}).click()
    await waitChip(qp,'待导师审核')
    const at=await login('student2',teacherPass,false); const atp=at.page
    await atp.getByRole('button',{name:'待我审核'}).waitFor(); await atp.waitForTimeout(700)
    await openPaper(atp,'Queue A 论文')
    await atp.locator('.lp-files li',{hasText:'Queue A 失败附件.txt'}).first().waitFor()
    await atp.locator('.lp-files li',{hasText:'Queue A 材料.txt'}).first().waitFor()
    console.log('reload reselect teacher sees both files PASS')
    await atp.screenshot({path:shots+'/desktop-retry-recovered.png'})
    console.log('queue isolation/retry/abandon/slow-upload/DAV/download PASS')
    await qs.browser.close(); await at.browser.close()
  } finally {
    for(const b of browsers) await b.close()
  }
})().catch(e=>{console.error(e.stack);process.exitCode=1})
