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
    async function openContext(mobile,colorScheme){
      const browser=await chromium.launch({executablePath:await chrome.executablePath(),args:chrome.args}); browsers.push(browser)
      const ctx=await browser.newContext({viewport: mobile?{width:390,height:844}:{width:1366,height:880},hasTouch:Boolean(mobile),isMobile:Boolean(mobile),colorScheme:colorScheme||'light',serviceWorkers:'block'})
      await ctx.route('**/*',r=>{ const u=new URL(r.request().url()); const blocked=/\/(cron\.php|apps\/(notifications|recommendations|user_status|dashboard|settings|contactsmenu)|ocs\/v2\.php\/apps\/(notifications|recommendations|user_status)|index\.php\/contactsmenu)/.test(u.pathname); return u.origin===origin&&!blocked?r.continue():r.abort() })
      return {ctx,browser}
    }
    async function login(user,password,mobile,colorScheme){
      const opened=await openContext(mobile,colorScheme); const ctx=opened.ctx; const page=await ctx.newPage(); page.setDefaultTimeout(15000)
      await page.goto(base+'/login',{waitUntil:'domcontentloaded',timeout:30000})
      await page.locator('input[name=user]').fill(user); await page.locator('input[name=password]').fill(password); await page.locator('button[type=submit]').click()
      await page.waitForFunction(()=>!window.location.pathname.startsWith('/login'),{timeout:30000})
      await page.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000})
      await page.getByRole('heading',{name:'论文归档'}).waitFor(); await page.getByRole('button',{name:'我的论文'}).waitFor()
      return {ctx,page,browser:opened.browser}
    }
    async function openPaper(page,title,touch){
      await page.getByText(title,{exact:true}).first().waitFor(); await page.locator('.lp-item').first().waitFor();
      const titles=await page.locator('.lp-item-title').allTextContents(); const index=titles.indexOf(title); assert(index>=0,'paper not found '+title)
      const item=page.locator('.lp-item').nth(index); if(touch) await item.tap(); else await item.click(); await page.locator('#lab-papers-r46.lp-has-detail').waitFor()
    }
    async function waitChip(page,needle){ const ok=t=>t.includes(needle); for(let i=0;i<40;i++){ const texts=await page.locator('.lp-chip-state').allTextContents(); if(texts.some(ok)) return; await page.waitForTimeout(500); } throw new Error('chip not reached '+needle+' '+JSON.stringify(await page.locator('.lp-chip-state').allTextContents())) }
    async function portalMenu(page){
      await page.getByRole('button',{name:'Open apps menu',exact:true}).click()
      const link=page.getByText('返回实验室门户',{exact:true}); await link.waitFor()
      const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/index.php/apps/portal_link/')),link.click()])
      assert.equal(response.status(),303); assert.equal(response.headers()['location'],'https://coder.lab.apple1ab.site/lab/')
    }
    async function nextBasic(page){ await page.locator('dialog').getByRole('button',{name:'下一步，上传材料'}).click(); await page.locator('dialog .lp-dialog-head h2').filter({hasText:'上传论文材料'}).waitFor() }
    async function addFile(page,name,content,button){
      const [chooser]=await Promise.all([page.waitForEvent('filechooser'),page.locator('dialog').getByRole('button',{name:button||'选择文件',exact:true}).click()])
      await chooser.setFiles({name,mimeType:'text/plain',buffer:Buffer.from(content)})
      await page.locator('dialog .lp-files li',{hasText:name}).last().waitFor()
    }
    async function fillReasons(page,dataReason,codeReason){
      const d=page.locator('dialog #lp-missing-data'); if(await d.count()) await d.fill(dataReason)
      const c=page.locator('dialog #lp-missing-code'); if(await c.count()) await c.fill(codeReason)
    }
    async function nextConfirm(page){ await page.locator('dialog').getByRole('button',{name:'下一步，核对材料'}).click(); await page.locator('dialog .lp-dialog-head h2').filter({hasText:'确认送审'}).waitFor() }
    async function submitWizard(page){ const btn=page.locator('dialog').getByRole('button',{name:/提交给|提交审核/}); await btn.click(); await page.locator('dialog').waitFor({state:'detached'}) }
    async function settleList(page){
      await page.locator('#lab-papers-r46 .lp-refresh:enabled').waitFor()
      await page.locator('.lp-list-pane,.lp-no-items').first().waitFor()
      if (await page.locator('.lp-no-items').count()) {
        assert.equal(await page.locator('.lp-list-pane, .lp-detail-pane, #lp-filter-button').count(),0,'empty state hides list and filters')
      }
    }
    async function openReview(page){
      await page.getByRole('button',{name:'我的论文'}).click(); await settleList(page);
      const response=page.waitForResponse(r=>r.url().includes('/papers?')&&r.url().includes('scope=review'));
      await page.getByRole('button',{name:'待我审核'}).click(); await response; await settleList(page);
    }
    async function newPaperToConfirm(page,title){
      await page.getByRole('button',{name:'新建论文'}).click();
      await page.locator('dialog textarea[name=title]').fill(title);
      await nextBasic(page);
      await page.locator('dialog select').first().selectOption('01-论文材料');
      await addFile(page,'正文.txt','paper');
      await fillReasons(page,'理论研究无数据','仅理论证明');
      await nextConfirm(page);
    }
    async function newPaperToStep2(page,title){
      await page.getByRole('button',{name:'新建论文'}).click();
      await page.locator('dialog textarea[name=title]').fill(title);
      await nextBasic(page);
      await page.locator('dialog select').first().selectOption('01-论文材料');
      await addFile(page,'正文.txt','paper');
      await fillReasons(page,'理论研究无数据','仅理论证明');
    }
    async function newTabForPaper(ctx,title){
      const page=await ctx.newPage(); page.setDefaultTimeout(15000);
      await page.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000});
      await page.getByRole('button',{name:'我的论文'}).waitFor();
      await openPaper(page,title);
      return page;
    }
    async function newPageForApp(ctx){
      const page=await ctx.newPage(); page.setDefaultTimeout(15000);
      await page.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000});
      await page.getByRole('button',{name:'我的论文'}).waitFor();
      return page;
    }
    async function adminRequest(page, method, path, fields) {
      return await page.evaluate(async ({method,path,fields})=>{
        const body=new URLSearchParams();
        for(const [key,value] of fields){ if(Array.isArray(value)) value.forEach((v)=>body.append(key,v)); else body.append(key,value); }
        const root=document.querySelector('#lab-papers-r46');
        const token=(root&&root.getAttribute('data-request-token'))||(window.OC&&window.OC.requestToken)||document.head.getAttribute('data-requesttoken')||'';
        const response=await fetch(path,{method,credentials:'same-origin',headers:{'OCS-APIRequest':'true','requesttoken':token,'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded'},body:body.toString()});
        return {status:response.status,text:await response.text()};
      },{method,path,fields});
    }
    async function ensureDarkTheme(page) {
      const current=async()=>await page.evaluate(()=> (document.body.getAttribute('data-themes')||'').includes('dark'));
      if(await current()) return true;
      const result=await adminRequest(page,'PUT','/ocs/v2.php/apps/theming/api/v1/theme/dark/enable',[]);
      if(result.status!==200){ console.log('R49 dark theme enable failed',result.status,result.text.slice(0,120)); return false; }
      await page.reload({waitUntil:'domcontentloaded'});
      await page.getByRole('heading',{name:'论文归档'}).waitFor(); await page.getByRole('button',{name:'我的论文'}).waitFor();
      return await current();
    }
    async function ensureSameNameAndZeroFixtures(adminPage) {
      const users=[
        {uid:'w4zero',password:'Tmp-W4Zero-9x',name:'No Advisor',group:'lab-students'},
        {uid:'w4same',password:'Tmp-W4Same-9x',name:'Same Names Student',group:'lab-students'},
        {uid:'w4teacher',password:'Tmp-W4Teacher-9x',name:'Teacher Two',group:'advisors'},
      ];
      for(const user of users){
        const created=await adminRequest(adminPage,'POST','/ocs/v2.php/cloud/users',[
          ['userid',user.uid],['password',user.password],['displayName',user.name],['groups[]',[user.group]],
        ]);
        if(created.status!==200 && !created.text.includes('User already exists')) throw new Error('fixture user creation failed '+user.uid+' '+created.status+' '+created.text.slice(0,160));
        const display=await adminRequest(adminPage,'PUT','/ocs/v2.php/cloud/users/'+user.uid,[['key','display'],['value',user.name]]);
        if(display.status!==200 && !display.text.includes('User already exists')) throw new Error('fixture display name failed '+user.uid+' '+display.status+' '+display.text.slice(0,160));
        const group=await adminRequest(adminPage,'POST','/ocs/v2.php/cloud/users/'+user.uid+'/groups',[['groupid',user.group]]);
        if(group.status!==200 && !group.text.includes('already')) throw new Error('fixture group failed '+user.uid+' '+group.status+' '+group.text.slice(0,160));
      }
      const assigned=await adminRequest(adminPage,'POST','/index.php/apps/lab_papers/api/v2/assign',[
        ['studentUid','w4same'],['advisorUids[]',['student2','w4teacher']],['reason','same-name fixture'],
      ]);
      if(assigned.status!==200) throw new Error('same-name advisor fixture failed '+assigned.status+' '+assigned.text.slice(0,160));
    }

    async function setTheme(page, theme) {
      const hasDark=await page.evaluate(()=> (document.body.getAttribute('data-themes')||'').includes('dark'));
      if (theme==='dark' && !hasDark) return false;
      await page.evaluate((t)=>{ for (const name of ['default','light','dark','highcontrast']) document.body.removeAttribute('data-theme-'+name); document.body.setAttribute('data-theme-'+(t==='light'?'default':t),''); }, theme);
      return true;
    }
    async function assertDialogLayout(page,label){
      const info=await page.evaluate(()=>{
        const d=document.querySelector('.lp-dialog'); if(!d) return {missing:true};
        const r=d.getBoundingClientRect(); const close=d.querySelector('.lp-dialog-close'); const cr=close?close.getBoundingClientRect():null;
        const buttons=[...d.querySelectorAll('.lp-dialog-footer button')]; const last=buttons.length?buttons[buttons.length-1].getBoundingClientRect():null;
        const labels=[...d.querySelectorAll('.lp-form label')].map(l=>{ const c=l.querySelector('input,select,textarea'); if(!c) return null; const lr=l.getBoundingClientRect(), cr2=c.getBoundingClientRect(); return {gap:cr2.top-lr.top, visible:cr2.width>0&&cr2.height>0}; }).filter(Boolean);
        const steps=[...d.querySelectorAll('.lp-step')].map(s=>s.getBoundingClientRect()); let stepOverlap=false; for(let i=0;i<steps.length;i++) for(let j=i+1;j<steps.length;j++){ const a=steps[i],b=steps[j]; if(!(a.right<=b.left||b.right<=a.left||a.bottom<=b.top||b.bottom<=a.top)) stepOverlap=true; }
        const narrow=window.matchMedia('(max-width: 800px)').matches;
        const rows=[...d.querySelectorAll('.lp-file-row')].map(row=>{ const main=row.querySelector('.lp-file-main'); const actions=row.querySelector('.lp-file-actions'); if(!main||!actions) return null; const mr=main.getBoundingClientRect(), ar=actions.getBoundingClientRect(); return {below:ar.top>=mr.bottom-1}; }).filter(Boolean);
        return {missing:false, iw:innerWidth, ih:innerHeight, docOverflow:document.documentElement.scrollWidth-innerWidth, dialogOverflow:d.scrollWidth-d.clientWidth, left:r.left,right:r.right,top:r.top,bottom:r.bottom, closeInside: cr? (cr.left>=r.left&&cr.right<=r.right&&cr.top>=r.top&&cr.bottom<=r.bottom):false, footerInside: last? (last.left>=0&&last.right<=innerWidth&&last.top>=0&&last.bottom<=innerHeight):false, footerVisible: last? last.width>0&&last.height>0:false, labelBad:labels.filter(x=>!x.visible||x.gap<8).length, stepOverlap, fileActionsOk: !narrow || rows.every((x)=>x.below)};
      });
      assert.equal(info.missing,false,label+': dialog missing');
      assert.ok(info.docOverflow<=1,label+': document horizontal overflow '+info.docOverflow);
      assert.ok(info.dialogOverflow<=1,label+': dialog horizontal overflow '+info.dialogOverflow);
      assert.ok(info.left>=-1 && info.right<=info.iw+1,label+': dialog outside viewport');
      assert.ok(info.closeInside,label+': close button not reachable');
      assert.ok(info.footerInside && info.footerVisible,label+': footer action not reachable');
      assert.equal(info.labelBad,0,label+': label/control overlap');
      assert.equal(info.stepOverlap,false,label+': stepper labels overlap');
      assert.equal(info.fileActionsOk,true,label+': narrow file actions are not grouped below the name');
    }
    let darkAvailable = true
    async function visualFlow(theme, mobile, prefix, title) {
      if(theme==='dark' && !darkAvailable){ console.log('dark theme not enabled in this instance; skip '+prefix); return; }
      const who=await login('student1',studentPass,mobile,theme); const page=who.page
      const applied=await setTheme(page,theme); if(theme==='dark' && !applied){ console.log('dark theme not enabled in this instance; skip '+prefix); await who.browser.close(); return; }
      await page.getByRole('button',{name:'新建论文'}).click()
      await page.locator('dialog textarea[name=title]').fill(title)
      await page.locator('dialog input[name=authors]').fill('陈一宁，林知远')
      assert.equal(await page.locator('dialog input[name=publishedAt]').count(),0,'planned submission has no publication date')
      await assertDialogLayout(page,prefix+' basic')
      await page.screenshot({path:shots+'/'+prefix+'-basic.png'})
      await nextBasic(page)
      assert.equal((await page.locator('dialog .lp-step-check').first().innerText()).trim(),'','completed step uses a non-font check')
      await page.locator('dialog select').first().selectOption('01-论文材料')
      await addFile(page,'论文.txt','paper')
      await page.locator('dialog select').first().selectOption('08-其他材料')
      await addFile(page,('a'.repeat(64)+'.txt'),'long-name')
      await page.locator('dialog').getByRole('button',{name:'下一步，核对材料'}).click(); await page.locator('dialog .lp-banner-error').waitFor()
      await fillReasons(page,'理论研究无数据','仅理论证明')
      if(theme==='dark'){ const danger=await page.locator('dialog .lp-btn-danger').first().evaluate((el)=>getComputedStyle(el).color); assert.equal(danger,'rgb(255, 180, 171)','dark delete text has raised contrast'); }
      await assertDialogLayout(page,prefix+' upload')
      await page.locator('dialog .lp-dialog-body').evaluate((el)=>{ el.scrollTop=0; })
      await page.screenshot({path:shots+'/'+prefix+'-upload.png'})
      await nextConfirm(page)
      await assertDialogLayout(page,prefix+' confirm')
      await page.screenshot({path:shots+'/'+prefix+'-confirm.png'})
      if(mobile){ await page.setViewportSize({width:390,height:640}); await assertDialogLayout(page,prefix+' confirm short'); await page.screenshot({path:shots+'/'+prefix+'-confirm-short.png'}); }
      await page.locator('dialog .lp-dialog-close').click(); await page.locator('dialog').waitFor({state:'detached'})
      await who.browser.close()
    }
    const student=await login('student1',studentPass,false,'light'); const sp=student.page
    await portalMenu(sp); await sp.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000}); await sp.getByRole('button',{name:'我的论文'}).waitFor()
    await setTheme(sp,'light'); darkAvailable=await sp.evaluate(()=> (document.body.getAttribute('data-themes')||'').includes('dark'))
    await sp.getByRole('button',{name:'新建论文'}).click()
    await sp.locator('dialog textarea[name=title]').fill('Desktop QA 论文')
    await sp.screenshot({path:shots+'/r47-02-basic-light.png'})
    await nextBasic(sp)
    await sp.locator('dialog select').first().selectOption('01-论文材料')
    await addFile(sp,'论文.txt','paper')
    const dlRow=sp.locator('dialog .lp-file-group').filter({hasText:'论文材料'}).first().locator('.lp-files li',{hasText:'论文.txt'}).first(); const dlLink=dlRow.getByRole('link',{name:'下载'}); assert.ok((await dlLink.getAttribute('href')).startsWith('/'))
    const [pdf]=await Promise.all([sp.waitForEvent('download'),dlLink.click()]); assert.equal(fs.readFileSync(await pdf.path()).toString(),'paper')
    await sp.locator('dialog select').first().selectOption('08-其他材料')
    await addFile(sp,'论文.txt','paper-other')
    await sp.locator('dialog').getByRole('button',{name:'从网盘选取'}).click()
    await sp.locator('dialog select').first().selectOption('Documents')
    await sp.locator('dialog .lp-dav-list li',{hasText:'import-personal.txt'}).getByRole('button',{name:'导入'}).click()
    await sp.locator('dialog .lp-dialog-close').click(); await sp.locator('dialog .lp-dialog-head h2').filter({hasText:'上传论文材料'}).waitFor()
    await sp.locator('dialog').getByRole('button',{name:'从网盘选取'}).click(); await sp.locator('dialog select').first().selectOption('datasets')
    await sp.locator('dialog .lp-dav-list li',{hasText:'existing.txt'}).getByRole('button',{name:'导入'}).click(); await sp.locator('dialog .lp-dialog-close').click(); await sp.locator('dialog .lp-dialog-head h2').filter({hasText:'上传论文材料'}).waitFor()
    const [multiChooser]=await Promise.all([sp.waitForEvent('filechooser'),sp.locator('dialog').getByRole('button',{name:'选择文件',exact:true}).click()])
    await multiChooser.setFiles([{name:'额外一.txt',mimeType:'text/plain',buffer:Buffer.from('extra-one')},{name:'额外二.txt',mimeType:'text/plain',buffer:Buffer.from('extra-two')}])
    await sp.locator('dialog .lp-files li',{hasText:'额外一.txt'}).waitFor(); await sp.locator('dialog .lp-files li',{hasText:'额外二.txt'}).waitFor()
    assert.equal(await sp.locator('dialog .lp-uploads li').count(),0,'completed uploads must not be listed twice')
    assert.ok(await sp.locator('dialog .lp-file-group').count() >= 2,'files are grouped by category')
    for (const folder of ['01-论文材料','02-原始数据','03-处理后数据','04-实验代码','05-模型与参数','06-实验结果','07-投稿与录用材料','08-其他材料']) await sp.locator('dialog select').first().selectOption(folder)
    await sp.locator('dialog select').first().selectOption('02-原始数据')
    const nestedDir=fs.mkdtempSync('/tmp/r47-nested-'); fs.mkdirSync(nestedDir+'/实验一'); fs.writeFileSync(nestedDir+'/实验一/样本.csv','nested')
    const [folderChooser]=await Promise.all([sp.waitForEvent('filechooser'),sp.locator('dialog').getByRole('button',{name:'选择文件夹'}).click()])
    await folderChooser.setFiles(nestedDir); await sp.locator('dialog .lp-files li',{hasText:'样本.csv'}).waitFor(); fs.rmSync(nestedDir,{recursive:true})
    const nestedRow=sp.locator('dialog .lp-files li',{hasText:'样本.csv'}).first(); assert.ok(!(await nestedRow.locator('.lp-file-name').innerText()).includes('02-原始数据'),'file row shortens repeated category path'); assert.ok((await nestedRow.locator('.lp-file-full code').textContent()).includes('02-原始数据/'),'full path remains inspectable')
    await fillReasons(sp,'理论研究无数据','仅理论证明')
    await sp.locator('dialog .lp-dialog-body').evaluate((el)=>{ el.scrollTop=0; })
    await sp.screenshot({path:shots+'/r47-02-upload-light.png'})
    await nextConfirm(sp)
    await sp.screenshot({path:shots+'/r47-02-confirm-light.png'})
    await sp.getByRole('button',{name:/显示更多/}).waitFor(); await sp.getByRole('button',{name:/显示更多/}).click(); assert.ok(await sp.locator('dialog .lp-file-row').count() >= 7,'confirm list can reveal all files')
    assert.equal(((await sp.locator('dialog').innerText()).match(/材料总数/g)||[]).length,1,'confirmation shows one overall total')
    let submitExecutions=0
    await sp.route('**/papers/*/submit',async route=>{ submitExecutions+=1; await new Promise(r=>setTimeout(r,500)); await route.continue() })
    const sb=sp.locator('dialog').getByRole('button',{name:/提交给|提交审核/}); await sb.click(); assert.equal(await sb.isDisabled(),true,'submit must disable while busy'); await sp.locator('dialog').waitFor({state:'detached'}); assert.equal(submitExecutions,1,'submit must run once')
    await waitChip(sp,'待导师审核')
    assert.equal(await sp.getByRole('button',{name:'添加文件'}).count(),0)
    console.log('desktop wizard submit PASS')

    const teacher=await login('student2',teacherPass,false,'light'); const tp=teacher.page
    await tp.getByRole('button',{name:'待我审核'}).waitFor(); await openPaper(tp,'Desktop QA 论文')
    await tp.getByRole('button',{name:'退回意见'}).waitFor(); await tp.getByRole('button',{name:'退回意见'}).click()
    await tp.locator('dialog textarea[name=reason]').fill('请补充图 3 原始数据。'); await tp.locator('dialog').getByRole('button',{name:'确认'}).click(); await tp.locator('dialog').waitFor({state:'detached'})
    await teacher.browser.close()

    await sp.reload({waitUntil:'domcontentloaded'}); await sp.getByRole('button',{name:'我的论文'}).waitFor(); await openPaper(sp,'Desktop QA 论文')
    await sp.getByText('导师退回，请补交后再提交').waitFor(); await sp.getByText('请补充图 3 原始数据。',{exact:true}).waitFor()
    await sp.getByRole('button',{name:'补交并重新提交'}).click(); await sp.locator('dialog .lp-dialog-head h2').filter({hasText:'上传论文材料'}).waitFor()
    await addFile(sp,'补充数据.txt','supp')
    await fillReasons(sp,'理论研究无数据','仅理论证明')
    await nextConfirm(sp); await submitWizard(sp); await waitChip(sp,'待导师审核')
    assert.equal(await sp.getByText('导师退回，请补交后再提交').count(),0)

    const teacher2=await login('student2',teacherPass,false,'light'); const tp2=teacher2.page
    await tp2.getByRole('button',{name:'待我审核'}).waitFor(); await openPaper(tp2,'Desktop QA 论文')
    await tp2.getByRole('button',{name:'确认通过'}).click(); await tp2.locator('.lp-chip-state').first().waitFor()
    console.log('desktop return/supplement/approve PASS')
    await sp.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000}); await sp.getByRole('button',{name:'我的论文'}).waitFor()
    const search=sp.locator('#lp-search'); await search.click(); await search.pressSequentially('abc'); assert.equal(await search.inputValue(),'abc'); await search.fill('论文'); assert.equal(await search.inputValue(),'论文'); await sp.locator('.lp-item').first().waitFor()
    console.log('search abc/中文 PASS')
    await sp.locator('#lp-filter-button').click()
    await sp.locator('#lp-filter-fields select').nth(1).selectOption('failed')
    await sp.getByRole('button',{name:'查看全部',exact:true}).click()
    await sp.locator('.lp-item').first().waitFor()
    assert.equal(await sp.locator('#lp-search').inputValue(),'')
    assert.equal(await sp.locator('#lp-filter-button').getAttribute('aria-expanded'),'false')
    console.log('reset empty filter PASS')
    // Admin export link
    const admin=await login('admin',adminPass,false,'light'); const ap=admin.page
    await ap.locator('.lp-export-menu summary').click()
    await ap.getByRole('button',{name:'导出台账'}).click(); const dl=ap.getByRole('link',{name:'下载导出文件'}); await dl.waitFor();
    assert.ok((await dl.getAttribute('href')).startsWith('/')); const [download]=await Promise.all([ap.waitForEvent('download'),dl.click()]); assert(fs.statSync(await download.path()).size>0)
    console.log('admin export PASS')

    // Mobile wizard and direct detail/back.
    const mobile=await login('student1',studentPass,true,'light'); const mp=mobile.page
    await mp.getByRole('button',{name:'新建论文'}).tap(); await mp.locator('dialog textarea[name=title]').fill('Mobile QA 论文')
    await nextBasic(mp); await mp.locator('dialog select').first().selectOption('01-论文材料'); await addFile(mp,'mobile.txt','mobile')
    await fillReasons(mp,'理论研究无数据','仅理论证明'); await nextConfirm(mp); await submitWizard(mp); await waitChip(mp,'待导师审核')
    await mp.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000}); await mp.getByRole('button',{name:'我的论文'}).waitFor(); await openPaper(mp,'Mobile QA 论文',true)
    assert.equal(await mp.locator('.lp-list-pane').isVisible(),false); await mp.getByRole('button',{name:/返回论文列表/}).tap(); assert.equal(await mp.locator('.lp-list-pane').isVisible(),true)
    await mp.screenshot({path:shots+'/r47-02-mobile-detail.png'})
    console.log('mobile wizard/detail PASS')
    // Visual matrix is generated by the local run.sh; the central smoke harness
    // skips it to stay within its 180s browser budget.
    if (process.env.W4_VISUAL === '1') {
      for (const theme of ['light','dark']) for (const mobile of [false,true]) {
        await visualFlow(theme, mobile, 'r48-'+theme+'-'+(mobile?'mobile':'desktop'), '面向复杂场景的多模态目标检测研究——长标题换行与窄屏检查')
      }
    }
    // R46 regression: failed init survives refresh, blocks confirm, and can be reselected.
    const qs=await login('student1',studentPass,false,'light'); const qp=qs.page
    let abortName='', abortChunk=false
    await qs.ctx.route('**/files/init', route=>{ const body=route.request().postData()||''; if(abortName&&body.includes(abortName)){ abortName=''; route.abort('failed'); } else route.continue() })
    await qs.ctx.route('**/files/chunk*', route=>{ if(abortChunk){ abortChunk=false; route.abort('failed'); return; } route.continue() })
    await qp.getByRole('button',{name:'新建论文'}).click(); await qp.locator('dialog textarea[name=title]').fill('Queue QA 论文'); await nextBasic(qp)
    await qp.locator('dialog select').first().selectOption('01-论文材料'); await addFile(qp,'正文.txt','body')
    abortChunk=true
    const [chunkChooser]=await Promise.all([qp.waitForEvent('filechooser'),qp.locator('dialog').getByRole('button',{name:'选择文件',exact:true}).click()])
    await chunkChooser.setFiles({name:'分片.txt',mimeType:'text/plain',buffer:Buffer.from('chunk')})
    const chunkRow=qp.locator('dialog .lp-uploads li',{hasText:'分片.txt'}); await chunkRow.filter({hasText:'上传失败'}).waitFor(); await chunkRow.getByRole('button',{name:'重试'}).click(); await qp.locator('dialog .lp-files li',{hasText:'分片.txt'}).waitFor()
    abortName='放弃附件.txt'
    const [abandonChooser]=await Promise.all([qp.waitForEvent('filechooser'),qp.locator('dialog').getByRole('button',{name:'选择文件',exact:true}).click()])
    await abandonChooser.setFiles({name:'放弃附件.txt',mimeType:'text/plain',buffer:Buffer.from('abandon')})
    const abandonRow=qp.locator('dialog .lp-uploads li',{hasText:'放弃附件.txt'}); await abandonRow.filter({hasText:'上传失败'}).waitFor(); qp.once('dialog',d=>d.accept()); await abandonRow.getByRole('button',{name:'放弃'}).click(); assert.equal(await qp.locator('dialog .lp-uploads li',{hasText:'放弃附件.txt'}).count(),0)
    abortName='失败附件.txt'
    const [qchooser]=await Promise.all([qp.waitForEvent('filechooser'),qp.locator('dialog').getByRole('button',{name:'选择文件',exact:true}).click()])
    await qchooser.setFiles({name:'失败附件.txt',mimeType:'text/plain',buffer:Buffer.from('failed')})
    await qp.locator('dialog .lp-uploads li',{hasText:'失败附件.txt'}).filter({hasText:'上传失败'}).waitFor()
    assert.ok((await qp.locator('dialog .lp-save-status').innerText()).includes('附件上传失败'),'failed upload must not be shown as fully saved')
    assert.ok((await qp.locator('dialog .lp-save-status').innerText()).includes('未全部保存'))
    qp.once('dialog',d=>d.accept()); await qp.locator('dialog .lp-dialog-close').click(); await qp.locator('dialog').waitFor({state:'detached'})
    await qp.reload({waitUntil:'domcontentloaded'}); await qp.getByRole('button',{name:'我的论文'}).waitFor(); await openPaper(qp,'Queue QA 论文')
    await qp.getByRole('button',{name:'继续编辑并提交'}).click(); await nextBasic(qp)
    const qrow=qp.locator('dialog .lp-uploads li',{hasText:'失败附件.txt'}); await qrow.filter({hasText:'待恢复'}).waitFor()
    await qp.locator('dialog').getByRole('button',{name:'下一步，核对材料'}).click(); await qp.locator('dialog .lp-banner-error').waitFor()
    const [qchooser2]=await Promise.all([qp.waitForEvent('filechooser'),qrow.getByRole('button',{name:'重新选择文件'}).click()])
    await qchooser2.setFiles({name:'失败附件.txt',mimeType:'text/plain',buffer:Buffer.from('failed')}); await qp.locator('dialog .lp-files li',{hasText:'失败附件.txt'}).waitFor()
    await fillReasons(qp,'理论研究无数据','仅理论证明'); await nextConfirm(qp); await submitWizard(qp); await waitChip(qp,'待导师审核')
    const qt=await login('student2',teacherPass,false,'light'); const qtp=qt.page
    await qtp.getByRole('button',{name:'待我审核'}).waitFor(); await openPaper(qtp,'Queue QA 论文')
    await qtp.locator('.lp-files li',{hasText:'失败附件.txt'}).waitFor(); await qt.browser.close(); await qs.browser.close(); console.log('refresh/reselect queue PASS')

    // Published paper requires a date only when status is published.
    const pub=await login('student1',studentPass,false,'light'); const pp=pub.page
    await pp.getByRole('button',{name:'新建论文'}).click(); await pp.locator('dialog textarea[name=title]').fill('Published QA')
    assert.equal(await pp.locator('dialog input[name=publishedAt]').count(),0,'planned submission hides publication date')
    await pp.locator('dialog select[name=publicationStatus]').selectOption('published'); await pp.locator('dialog input[name=publishedAt]').waitFor(); await pp.locator('dialog').getByRole('button',{name:'下一步，上传材料'}).click()
    await pp.locator('dialog .lp-banner-error').waitFor(); assert.ok((await pp.locator('dialog .lp-banner-error').innerText()).includes('发表日期'))
    await pp.locator('dialog input[name=publishedAt]').fill('2025-06-01')
    await pp.locator('dialog select[name=publicationStatus]').selectOption('planned'); assert.equal(await pp.locator('dialog input[name=publishedAt]').count(),0,'date hidden again without losing value')
    await pp.locator('dialog select[name=publicationStatus]').selectOption('published'); assert.equal(await pp.locator('dialog input[name=publishedAt]').inputValue(),'2025-06-01','switching status preserves publication date')
    await pp.locator('dialog').getByRole('button',{name:'下一步，上传材料'}).click(); await pp.locator('dialog .lp-dialog-head h2').filter({hasText:'上传论文材料'}).waitFor()
    await pp.locator('dialog .lp-dialog-close').click(); await pp.locator('dialog').waitFor({state:'detached'}); await pub.browser.close(); console.log('published date validation PASS')

    // R47-02 concurrency 1: A confirms while B saves a different title.
    const sctx=student.ctx; const tpage=teacher2.page; const admpage=admin.page
    const a1=await newPageForApp(sctx)
    await newPaperToConfirm(a1,'甲页确认的标题')
    assert.ok((await a1.locator('dialog').innerText()).includes('甲页确认的标题'))
    const b1=await newTabForPaper(sctx,'甲页确认的标题')
    await b1.getByRole('button',{name:'继续编辑并提交'}).click()
    await b1.locator('dialog textarea[name=title]').fill('乙页修改未核对'); await nextBasic(b1)
    assert.ok((await a1.locator('dialog').innerText()).includes('甲页确认的标题'),'first tab still shows the reviewed title')
    const [conflict1]=await Promise.all([a1.waitForResponse(r=>r.url().endsWith('/submit')),a1.locator('dialog').getByRole('button',{name:/提交给|提交审核/}).click()])
    assert.equal(conflict1.status(),409,'stale confirmation is rejected by server')
    await a1.locator('dialog .lp-conflict').waitFor(); assert.ok((await a1.locator('dialog .lp-conflict').innerText()).includes('重新加载页面')); await a1.screenshot({path:shots+'/r47-02-conflict.png'})
    await openReview(tpage)
    const teacherBefore1=await tpage.locator('.lp-item-title').allTextContents()
    console.log('conflict-before teacher titles',JSON.stringify(teacherBefore1))
    assert.equal(teacherBefore1.filter((x)=>x==='乙页修改未核对').length,0,'unreviewed title must not reach teacher')
    await a1.reload({waitUntil:'domcontentloaded'}); await a1.getByRole('button',{name:'我的论文'}).waitFor(); await settleList(a1); await openPaper(a1,'乙页修改未核对')
    await a1.getByRole('button',{name:'继续编辑并提交'}).click(); await nextBasic(a1); await nextConfirm(a1)
    assert.ok((await a1.locator('dialog').innerText()).includes('乙页修改未核对'),'reloaded wizard shows saved B title')
    await a1.locator('dialog').getByRole('button',{name:/提交给|提交审核/}).click(); await a1.locator('dialog').waitFor({state:'detached'}); await waitChip(a1,'待导师审核')
    await openReview(tpage)
    const teacherAfter1=await tpage.locator('.lp-item-title').allTextContents()
    console.log('conflict-after teacher titles',JSON.stringify(teacherAfter1))
    assert.equal(teacherAfter1.filter((x)=>x==='乙页修改未核对').length,1,'teacher receives exactly one reviewed paper')
    await a1.close(); await b1.close()
    console.log('two-tab stale submit conflicts and reload confirmation PASS')

    // R47-02 concurrency 2: A edits an old form while B saves first.
    const a2=await newPageForApp(sctx)
    await a2.getByRole('button',{name:'新建论文'}).click(); await a2.locator('dialog textarea[name=title]').fill('甲编辑旧表单'); await nextBasic(a2)
    await a2.locator('dialog .lp-dialog-close').click(); await a2.locator('dialog').waitFor({state:'detached'})
    await a2.getByRole('button',{name:'继续编辑并提交'}).click(); await a2.locator('dialog textarea[name=title]').fill('甲页旧表单标题')
    const b2=await newTabForPaper(sctx,'甲编辑旧表单')
    await b2.getByRole('button',{name:'继续编辑并提交'}).click(); await b2.locator('dialog textarea[name=title]').fill('乙页先保存标题'); await nextBasic(b2)
    const [conflict2]=await Promise.all([a2.waitForResponse(r=>r.url().endsWith('/save')),a2.locator('dialog').getByRole('button',{name:'下一步，上传材料'}).click()])
    assert.equal(conflict2.status(),409,'old form save is rejected')
    assert.equal(await a2.locator('dialog textarea[name=title]').inputValue(),'甲页旧表单标题','unsaved old input preserved')
    await a2.locator('dialog .lp-conflict').waitFor()
    await b2.reload({waitUntil:'domcontentloaded'}); await b2.getByRole('button',{name:'我的论文'}).waitFor(); await settleList(b2); await openPaper(b2,'乙页先保存标题')
    assert.equal(await b2.locator('.lp-detail h2').innerText(),'乙页先保存标题','newer B title was not overwritten by old A form')
    await a2.close(); await b2.close(); console.log('stale edit cannot overwrite newer save PASS')

    // R47-02 saveWizardMeta uses the revision visible in step 2, never a fresh fetch.
    const a6=await newPageForApp(sctx); await newPaperToStep2(a6,'材料保存核对标题')
    const b6=await newTabForPaper(sctx,'材料保存核对标题')
    await b6.getByRole('button',{name:'继续编辑并提交'}).click(); await b6.locator('dialog textarea[name=title]').fill('乙页材料保存标题'); await nextBasic(b6)
    const [conflict6]=await Promise.all([a6.waitForResponse(r=>r.url().endsWith('/save')),a6.locator('dialog').getByRole('button',{name:'下一步，核对材料'}).click()])
    assert.equal(conflict6.status(),409,'step-2 material save uses the visible revision')
    await a6.locator('dialog .lp-conflict').waitFor()
    await b6.reload({waitUntil:'domcontentloaded'}); await b6.getByRole('button',{name:'我的论文'}).waitFor(); await settleList(b6); await openPaper(b6,'乙页材料保存标题')
    assert.equal(await b6.locator('.lp-detail h2').innerText(),'乙页材料保存标题','step-2 save did not overwrite the newer title')
    await a6.close(); await b6.close(); console.log('step-2 save stale revision guard PASS')

    // R47-02 concurrency 3: B appends an attachment after A's confirmation.
    const a3=await newPageForApp(sctx)
    await newPaperToConfirm(a3,'附件核对标题')
    const b3=await newTabForPaper(sctx,'附件核对标题')
    await b3.getByRole('button',{name:'继续编辑并提交'}).click(); await nextBasic(b3)
    await b3.locator('dialog select').first().selectOption('01-论文材料'); await addFile(b3,'新增附件.txt','extra-attachment')
    const [conflict3]=await Promise.all([a3.waitForResponse(r=>r.url().endsWith('/submit')),a3.locator('dialog').getByRole('button',{name:/提交给|提交审核/}).click()])
    assert.equal(conflict3.status(),409,'new attachment invalidates stale confirmation')
    await a3.locator('dialog .lp-conflict').waitFor()
    await openReview(tpage)
    assert.equal(await tpage.getByText('附件核对标题',{exact:true}).count(),0,'attachment-conflicted paper not submitted')
    await a3.close(); await b3.close(); console.log('attachment change requires re-confirmation PASS')

    // R47-02 concurrency 4: admin reassigns advisor after A's confirmation.
    const a4=await newPageForApp(sctx)
    await newPaperToConfirm(a4,'改派核对标题')
    await admpage.reload({waitUntil:'domcontentloaded'}); await admpage.getByRole('button',{name:'我的论文'}).waitFor(); await settleList(admpage); await openPaper(admpage,'改派核对标题')
    await admpage.getByRole('button',{name:'改派导师'}).click(); await admpage.locator('dialog select[name=advisorUid]').selectOption({index:0}); await admpage.locator('dialog textarea[name=reason]').fill('并发改派核对'); await admpage.locator('dialog').getByRole('button',{name:'确认改派'}).click(); await admpage.locator('dialog').waitFor({state:'detached'})
    const [conflict4]=await Promise.all([a4.waitForResponse(r=>r.url().endsWith('/submit')),a4.locator('dialog').getByRole('button',{name:/提交给|提交审核/}).click()])
    assert.equal(conflict4.status(),409,'advisor reassignment invalidates stale confirmation')
    await a4.locator('dialog .lp-conflict').waitFor()
    await openReview(tpage)
    assert.equal(await tpage.getByText('改派核对标题',{exact:true}).count(),0,'reassigned paper not submitted with old confirmation')
    await a4.close(); console.log('advisor change requires re-confirmation PASS')

    // R47-02 busy step switch guard.
    const a5=await newPageForApp(sctx)
    await newPaperToStep2(a5,'忙碌切换标题')
    await a5.route('**/papers/*/save',async route=>{ await new Promise((resolve)=>setTimeout(resolve,400)); await route.continue(); })
    await a5.locator('dialog').getByRole('button',{name:'下一步，核对材料'}).click()
    assert.equal(await a5.locator('dialog').getByRole('button',{name:'上一步'}).isDisabled(),true,'step switch blocked while save is busy')
    assert.equal(await a5.locator('dialog .lp-dialog-close').isDisabled(),true,'close blocked while save is busy')
    await a5.locator('dialog .lp-dialog-head h2').filter({hasText:'确认送审'}).waitFor()
    await a5.locator('dialog .lp-dialog-close').click(); await a5.locator('dialog').waitFor({state:'detached'}); await a5.close(); console.log('busy step switch guard PASS')

    // R47-02 isolated zero-advisor and same-name cases. Fixture users are created only in this throwaway instance.
    await ensureSameNameAndZeroFixtures(admpage)
    const same=await login('w4same','Tmp-W4Same-9x',false,'light'); const samePage=same.page
    await samePage.getByRole('button',{name:'新建论文'}).click(); await samePage.locator('dialog .lp-advisor-block').waitFor()
    assert.ok((await samePage.locator('dialog').innerText()).includes('导师姓名相同'),'same-name advisors are not presented as blind choices')
    assert.ok((await samePage.locator('dialog').innerText()).includes('管理员'),'same-name guidance points to administrator')
    assert.equal(await samePage.locator('dialog select[name=advisorUid]').count(),0,'ambiguous same-name select is not offered')
    assert.ok(!/w4teacher|student2/.test(await samePage.locator('dialog').innerText()),'raw UIDs are not exposed in ambiguous choices')
    await samePage.screenshot({path:shots+'/r47-02-same-name.png'})
    await samePage.locator('dialog .lp-dialog-close').click(); await samePage.locator('dialog').waitFor({state:'detached'}); await same.browser.close()
    const zero=await login('w4zero','Tmp-W4Zero-9x',false,'light'); const zeroPage=zero.page
    await zeroPage.getByRole('button',{name:'新建论文'}).click(); await zeroPage.locator('dialog .lp-banner-warn').waitFor()
    assert.ok((await zeroPage.locator('dialog .lp-banner-warn').innerText()).includes('尚未绑定导师'),'zero-advisor warning is explicit')
    assert.equal(await zeroPage.locator('dialog select[name=advisorUid]').count(),0,'no fake advisor is invented')
    await zeroPage.screenshot({path:shots+'/r47-02-zero-advisor.png'})
    await zeroPage.locator('dialog .lp-dialog-close').click(); await zeroPage.locator('dialog').waitFor({state:'detached'}); await zero.browser.close()
    console.log('zero-advisor and same-name isolated cases PASS')

    // R48 save draft: save state, retry, no duplicate, partial drafts, recovery, save-and-exit, stale page.
    const dpage=await newPageForApp(sctx); await setTheme(dpage,'light')
    let createAttempts=0
    await dpage.route('**/papers', async route=>{
      if(route.request().method()!=='POST') return route.continue()
      createAttempts+=1
      if(createAttempts===1){ await route.abort('failed'); return }
      await new Promise((resolve)=>setTimeout(resolve,450)); await route.continue()
    })
    await dpage.getByRole('button',{name:'新建论文'}).click()
    let dstatus=dpage.locator('dialog .lp-save-status')
    await dstatus.waitFor(); assert.equal(await dstatus.getAttribute('data-state'),'unsaved','new draft starts unsaved')
    await dpage.locator('dialog textarea[name=title]').fill('保存草稿 QA')
    assert.equal(await dstatus.getAttribute('data-state'),'unsaved')
    await dpage.locator('dialog').getByRole('button',{name:'保存草稿'}).click()
    await dpage.locator('dialog .lp-save-status[data-state=failed]').waitFor()
    assert.ok((await dpage.locator('dialog').innerText()).includes('保存失败'),'save failure is visible')
    assert.equal(await dpage.locator('dialog textarea[name=title]').inputValue(),'保存草稿 QA','failed save keeps input')
    await dpage.screenshot({path:shots+'/r48-save-failed.png'})
    const createResponse=dpage.waitForResponse(r=>r.request().method()==='POST'&&r.url().endsWith('/papers'))
    await dpage.locator('dialog').getByRole('button',{name:'保存草稿'}).click()
    await dpage.locator('dialog .lp-save-status[data-state=saving]').waitFor()
    await dpage.screenshot({path:shots+'/r48-save-saving.png'})
    assert.equal((await createResponse).status(),201)
    await dpage.locator('dialog .lp-save-status[data-state=saved]').waitFor()
    const repeatSave=dpage.waitForResponse(r=>r.url().endsWith('/save'))
    await dpage.locator('dialog').getByRole('button',{name:'保存草稿'}).click()
    assert.equal((await repeatSave).status(),200)
    await dpage.locator('dialog .lp-save-status[data-state=saved]').waitFor()
    await nextBasic(dpage)
    const partialSave=dpage.waitForResponse(r=>r.url().endsWith('/save'))
    await dpage.locator('dialog').getByRole('button',{name:'保存草稿'}).click(); assert.equal((await partialSave).status(),200)
    await dpage.locator('dialog .lp-save-status[data-state=saved]').waitFor()
    await dpage.route('**/files/chunk*',async route=>{ await new Promise((resolve)=>setTimeout(resolve,650)); await route.continue() })
    const [saveChooser]=await Promise.all([dpage.waitForEvent('filechooser'),dpage.locator('dialog').getByRole('button',{name:'选择文件',exact:true}).click()])
    await saveChooser.setFiles({name:'draft-file.txt',mimeType:'text/plain',buffer:Buffer.from('draft-file')})
    await dpage.locator('dialog .lp-save-status').filter({hasText:'附件上传中'}).waitFor()
    assert.ok((await dpage.locator('dialog .lp-save-status').innerText()).includes('未全部保存'))
    await dpage.screenshot({path:shots+'/r48-save-uploading.png'})
    await dpage.locator('dialog .lp-files li',{hasText:'draft-file.txt'}).waitFor()
    await dpage.waitForFunction(()=>{ const s=document.querySelector('.lp-save-status'); return s && s.getAttribute('data-state')==='saved' && !s.textContent.includes('附件上传中') && !s.textContent.includes('未全部保存'); })
    await fillReasons(dpage,'理论研究无数据','仅理论证明')
    await dpage.locator('dialog .lp-save-status[data-state=unsaved]').waitFor()
    const attachmentSave=dpage.waitForResponse(r=>r.url().endsWith('/save'))
    await dpage.locator('dialog').getByRole('button',{name:'保存草稿'}).click(); assert.equal((await attachmentSave).status(),200)
    await dpage.locator('dialog .lp-save-status[data-state=saved]').waitFor()
    await dpage.locator('dialog .lp-dialog-close').click(); await dpage.locator('dialog').waitFor({state:'detached'})
    await dpage.reload({waitUntil:'domcontentloaded'}); await dpage.getByRole('button',{name:'我的论文'}).waitFor(); await settleList(dpage)
    await dpage.locator('.lp-item-title').filter({hasText:'保存草稿 QA'}).first().waitFor()
    const draftTitles=await dpage.locator('.lp-item-title').allTextContents(); assert.equal(draftTitles.filter((t)=>t==='保存草稿 QA').length,1,'repeated saves do not duplicate the draft: '+JSON.stringify(draftTitles))
    await openPaper(dpage,'保存草稿 QA'); await dpage.getByRole('button',{name:'继续编辑并提交'}).click()
    assert.equal(await dpage.locator('dialog textarea[name=title]').inputValue(),'保存草稿 QA')
    await nextBasic(dpage); await dpage.locator('dialog .lp-files li',{hasText:'draft-file.txt'}).waitFor()
    assert.equal(await dpage.locator('#lp-missing-data').inputValue(),'理论研究无数据'); assert.equal(await dpage.locator('#lp-missing-code').inputValue(),'仅理论证明')
    await nextConfirm(dpage)
    const exitSave=dpage.waitForResponse(r=>r.url().endsWith('/save'))
    await dpage.locator('dialog').getByRole('button',{name:'保存并退出'}).click(); assert.equal((await exitSave).status(),200)
    await dpage.locator('dialog').waitFor({state:'detached'})
    assert.equal(await dpage.locator('.lp-detail h2').innerText(),'保存草稿 QA')
    // stale save form
    await dpage.getByRole('button',{name:'继续编辑并提交'}).click(); await dpage.locator('dialog textarea[name=title]').fill('保存草稿旧表单')
    const dother=await newTabForPaper(sctx,'保存草稿 QA')
    await dother.getByRole('button',{name:'继续编辑并提交'}).click(); await dother.locator('dialog textarea[name=title]').fill('保存草稿新标题')
    const otherSave=dother.waitForResponse(r=>r.url().endsWith('/save'))
    await dother.locator('dialog').getByRole('button',{name:'保存草稿'}).click(); assert.equal((await otherSave).status(),200)
    const [saveConflict]=await Promise.all([dpage.waitForResponse(r=>r.url().endsWith('/save')),dpage.locator('dialog').getByRole('button',{name:'保存草稿'}).click()])
    assert.equal(saveConflict.status(),409,'stale save draft is rejected')
    await dpage.locator('dialog .lp-conflict').waitFor(); assert.equal(await dpage.locator('dialog textarea[name=title]').inputValue(),'保存草稿旧表单')
    await dother.reload({waitUntil:'domcontentloaded'}); await dother.getByRole('button',{name:'我的论文'}).waitFor(); await settleList(dother); await openPaper(dother,'保存草稿新标题')
    assert.equal(await dother.locator('.lp-detail h2').innerText(),'保存草稿新标题','old save cannot overwrite newer title')
    await dpage.close(); await dother.close(); console.log('save draft states, retry, recovery and stale page PASS')

    // R48 withdraw: cancel/confirm, retain material, enter edit, re-submit.
    const wpage=await newPageForApp(sctx); await setTheme(wpage,'light'); await openPaper(wpage,'Mobile QA 论文')
    assert.equal(await wpage.getByRole('button',{name:'保存草稿',exact:true}).count(),0,'review original offers no save draft')
    assert.equal(await wpage.getByRole('button',{name:'选择文件',exact:true}).count(),0,'review original files stay read-only')
    assert.equal(await wpage.getByRole('button',{name:'重命名',exact:true}).count(),0,'review original files cannot be renamed')
    let withdrawPosts=0
    wpage.on('request',(request)=>{ if(request.method()==='POST'&&request.url().endsWith('/withdraw')) withdrawPosts+=1 })
    const withdrawButton=wpage.getByRole('button',{name:'撤回并编辑'}); await withdrawButton.waitFor()
    await withdrawButton.click(); await wpage.locator('dialog').waitFor()
    const withdrawCopy=await wpage.locator('dialog').innerText()
    assert.ok(withdrawCopy.includes('移出导师待审核'),'withdraw copy explains leaving review')
    assert.match(withdrawCopy,/版本.*附件.*保留/,'withdraw copy explains retained paper/files')
    assert.ok(withdrawCopy.includes('重新送审'),'withdraw copy explains re-submit')
    await wpage.screenshot({path:shots+'/r48-withdraw.png'})
    await wpage.locator('dialog').getByRole('button',{name:'暂不撤回'}).click(); await wpage.locator('dialog').waitFor({state:'detached'})
    assert.equal(withdrawPosts,0,'cancel does not POST withdraw'); await wpage.locator('.lp-chip-state').filter({hasText:'待导师审核'}).waitFor()
    await withdrawButton.click()
    const [withdrawResponse]=await Promise.all([wpage.waitForResponse(r=>r.url().endsWith('/withdraw')),wpage.locator('dialog').getByRole('button',{name:'确认撤回并编辑'}).click()])
    assert.equal(withdrawResponse.status(),200)
    await wpage.locator('dialog .lp-dialog-head h2').filter({hasText:'编辑论文'}).waitFor()
    assert.equal(await wpage.locator('dialog textarea[name=title]').inputValue(),'Mobile QA 论文')
    assert.ok((await wpage.locator('dialog').innerText()).includes('版本 1'),'withdraw keeps the same paper version')
    await openReview(tpage); assert.equal(await tpage.getByText('Mobile QA 论文',{exact:true}).count(),0,'withdrawn paper leaves review list')
    await wpage.locator('dialog textarea[name=title]').fill('Mobile QA 撤回后再送'); await nextBasic(wpage)
    await wpage.locator('dialog .lp-files li',{hasText:'mobile.txt'}).waitFor()
    await nextConfirm(wpage); await submitWizard(wpage); await waitChip(wpage,'待导师审核')
    assert.ok((await wpage.locator('.lp-history').innerText()).includes('撤回'),'withdraw history is retained after re-submit')
    await openReview(tpage); assert.equal(await tpage.getByText('Mobile QA 撤回后再送',{exact:true}).count(),1,'withdrawn paper is re-submitted once')
    if(await setTheme(wpage,'dark')){ await wpage.getByRole('button',{name:'撤回并编辑'}).click(); await wpage.screenshot({path:shots+'/r48-withdraw-dark.png'}); await wpage.locator('dialog').getByRole('button',{name:'暂不撤回'}).click(); await setTheme(wpage,'light') }
    const mobileWithdraw=await mobile.ctx.newPage(); mobileWithdraw.setDefaultTimeout(15000)
    await mobileWithdraw.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:30000}); await mobileWithdraw.getByRole('button',{name:'我的论文'}).waitFor(); await settleList(mobileWithdraw); await setTheme(mobileWithdraw,'light'); await openPaper(mobileWithdraw,'Mobile QA 撤回后再送')
    await mobileWithdraw.getByRole('button',{name:'撤回并编辑'}).click(); await mobileWithdraw.screenshot({path:shots+'/r48-withdraw-mobile.png'}); await mobileWithdraw.locator('dialog').getByRole('button',{name:'暂不撤回'}).click()
    if(await setTheme(mobileWithdraw,'dark')){ await mobileWithdraw.getByRole('button',{name:'撤回并编辑'}).click(); await mobileWithdraw.screenshot({path:shots+'/r48-withdraw-mobile-dark.png'}); await mobileWithdraw.locator('dialog').getByRole('button',{name:'暂不撤回'}).click() }
    await mobileWithdraw.close()
    await wpage.close(); console.log('withdraw cancel/confirm/retain/edit/re-submit PASS')

    // R48 withdraw 409 on a stale old page after admin reassignment.
    const stalePage=await newPageForApp(sctx); await openPaper(stalePage,'Queue QA 论文')
    await stalePage.getByRole('button',{name:'撤回并编辑'}).waitFor()
    await admpage.reload({waitUntil:'domcontentloaded'}); await admpage.getByRole('button',{name:'我的论文'}).waitFor(); await settleList(admpage); await openPaper(admpage,'Queue QA 论文')
    await admpage.getByRole('button',{name:'改派导师'}).click(); await admpage.locator('dialog select[name=advisorUid]').selectOption({index:0}); await admpage.locator('dialog textarea[name=reason]').fill('R48 撤回并发核对'); await admpage.locator('dialog').getByRole('button',{name:'确认改派'}).click(); await admpage.locator('dialog').waitFor({state:'detached'})
    await stalePage.getByRole('button',{name:'撤回并编辑'}).click()
    const [staleWithdraw]=await Promise.all([stalePage.waitForResponse(r=>r.url().endsWith('/withdraw')),stalePage.locator('dialog').getByRole('button',{name:'确认撤回并编辑'}).click()])
    assert.equal(staleWithdraw.status(),409,'stale withdraw is rejected')
    await stalePage.locator('.lp-banner-error').filter({hasText:'撤回未完成'}).waitFor(); assert.ok((await stalePage.locator('.lp-banner-error').innerText()).includes('核对'),'withdraw 409 asks for re-check')
    assert.equal(await stalePage.locator('dialog').count(),0,'stale withdraw does not enter edit')
    await stalePage.locator('.lp-chip-state').filter({hasText:'待导师审核'}).waitFor()
    await openReview(tpage); assert.equal(await tpage.getByText('Queue QA 论文',{exact:true}).count(),1,'stale withdraw does not auto-submit or remove')
    await stalePage.close(); console.log('withdraw 409 stale page PASS')

    // R48 locked originals expose no save/withdraw/edit controls.
    const locked=await newPageForApp(sctx); await openPaper(locked,'Desktop QA 论文')
    assert.equal(await locked.getByRole('button',{name:'撤回并编辑',exact:true}).count(),0,'approved original offers no withdraw')
    assert.equal(await locked.getByRole('button',{name:'保存草稿',exact:true}).count(),0,'locked original offers no save draft')
    assert.equal(await locked.getByRole('button',{name:'保存并退出',exact:true}).count(),0,'locked original offers no save and exit')
    assert.equal(await locked.getByRole('button',{name:'继续编辑并提交',exact:true}).count(),0,'locked original cannot enter edit')
    assert.equal(await locked.getByRole('button',{name:'编辑基本信息',exact:true}).count(),0,'locked original cannot edit basics')
    await locked.close(); console.log('locked original controls PASS')

    // R49 layout: long author/DOI/project/notes and an empty venue, both roles,
    // every width and theme. Measure first, screenshot, assert afterwards.
    const layoutStudent=await newPageForApp(sctx)
    if(!(await ensureDarkTheme(layoutStudent))) throw new Error('R49 dark theme unavailable for student fixture')
    await layoutStudent.getByRole('button',{name:'新建论文'}).click()
    await layoutStudent.locator('dialog textarea[name=title]').fill('布局长字段验收论文')
    await layoutStudent.locator('dialog input[name=authors]').fill('张三，李四，王五，赵六，钱七，孙八，周九，吴十，郑十一，王十二，冯十三，陈十四')
    await layoutStudent.locator('dialog select[name=publicationStatus]').selectOption('accepted')
    await layoutStudent.locator('dialog details.lp-more summary').click()
    await layoutStudent.locator('dialog input[name=doi]').fill('10.12345/r49-long-doi-identifier-for-layout-regression-2026-0001')
    await layoutStudent.locator('dialog input[name=project]').fill('LAB-R49-LAYOUT-2026-0001-EXTREMELY-LONG-PROJECT-NUMBER')
    await layoutStudent.locator('dialog textarea[name=notes]').fill('第一行备注：长字段布局回归\n第二行备注：保留换行与断行\n第三行备注：空值同排')
    await nextBasic(layoutStudent)
    await layoutStudent.locator('dialog select').first().selectOption('01-论文材料')
    await addFile(layoutStudent,'layout.txt','layout')
    await fillReasons(layoutStudent,'理论研究无数据','仅理论证明')
    await nextConfirm(layoutStudent); await submitWizard(layoutStudent); await waitChip(layoutStudent,'待导师审核')
    if(!(await ensureDarkTheme(tpage))) throw new Error('R49 dark theme unavailable for teacher fixture')
    await openReview(tpage); await openPaper(tpage,'布局长字段验收论文')
    async function measureMetaGrid(page){
      return await page.evaluate(()=>{
        const grid=document.querySelector('#lab-papers-r46 .lp-detail .lp-meta-grid');
        if(!grid) return {missing:true};
        const cells=[...grid.children].filter((cell)=>cell.querySelector('dt')&&cell.querySelector('dd')).map((cell,index)=>{
          const dt=cell.querySelector('dt'),dd=cell.querySelector('dd');
          const cr=cell.getBoundingClientRect(),lr=dt.getBoundingClientRect(),vr=dd.getBoundingClientRect();
          return {index,label:dt.innerText.trim(),value:dd.innerText.trim(),cellTop:cr.top,cellLeft:cr.left,cellRight:cr.right,cellWidth:cr.width,labelTop:lr.top,labelLeft:lr.left,labelBottom:lr.bottom,valueTop:vr.top,valueLeft:vr.left,valueRight:vr.right,valueBottom:vr.bottom,valueWidth:vr.width,valueHeight:vr.height,valueOverflow:dd.scrollWidth-dd.clientWidth};
        });
        const rows=[];
        cells.forEach((c)=>{ const row=rows.find((r)=>Math.abs(r.top-c.cellTop)<=2); if(row) row.cells.push(c); else rows.push({top:c.cellTop,cells:[c]}); });
        const rowStats=rows.map((r)=>({cells:r.cells.length,labelSpread:Math.max(...r.cells.map((c)=>c.labelTop))-Math.min(...r.cells.map((c)=>c.labelTop)),valueSpread:Math.max(...r.cells.map((c)=>c.valueTop))-Math.min(...r.cells.map((c)=>c.valueTop)),mixed:r.cells.some((c)=>c.value==='—')&&r.cells.some((c)=>c.value!=='—')}));
        const notes=cells.find((c)=>c.label==='备注');
        const detail=document.querySelector('.lp-detail');
        return {missing:false,cells,rows:rowStats,leftDelta:Math.max(...cells.map((c)=>Math.abs(c.valueLeft-c.labelLeft))),belowDelta:Math.min(...cells.map((c)=>c.valueTop-c.labelBottom)),valueOverflow:Math.max(...cells.map((c)=>c.valueOverflow)),gridOverflow:grid.scrollWidth-grid.clientWidth,detailOverflow:detail?detail.scrollWidth-detail.clientWidth:0,pageOverflow:document.documentElement.scrollWidth-innerWidth,notesHasNewline:Boolean(notes&&notes.value.includes('\n')),cellWidths:[...new Set(cells.map((c)=>Math.round(c.cellWidth)))],authorsHeight:cells.find((c)=>c.label==='作者')?.valueHeight||0,doiHeight:cells.find((c)=>c.label==='DOI')?.valueHeight||0,projectHeight:cells.find((c)=>c.label==='项目编号')?.valueHeight||0,notesHeight:cells.find((c)=>c.label==='备注')?.valueHeight||0};
      });
    }
    const layoutPrefix=process.env.R49_PREFIX||'r49';
    const layoutResults=[]
    for(const [role,page] of [['student',layoutStudent],['teacher',tpage]]){
      for(const width of [390,1100,1366,1536,1920]){
        await page.setViewportSize({width,height:width===390?844:880})
        for(const theme of ['light','dark']){
          assert.equal(await setTheme(page,theme),true,'R49 theme '+theme+' available')
          await page.locator('.lp-detail .lp-meta-grid').scrollIntoViewIfNeeded()
          const measured=await measureMetaGrid(page)
          const fileGaps=await page.locator('.lp-detail .lp-file-group').first().evaluate(group=>{
            function apart(left,right){
              const a=group.querySelector(left).getBoundingClientRect(), b=group.querySelector(right).getBoundingClientRect()
              return Math.max(b.left-a.right,b.top-a.bottom)
            }
            return [apart('.lp-file-group-head strong','.lp-file-group-head .lp-meta'),
              apart('.lp-file-name','.lp-file-size'),apart('.lp-file-actions button','.lp-file-actions a')]
          })
          assert(fileGaps.every(gap=>gap>=3),role+' '+width+' names, sizes and actions must be separated '+fileGaps)
          const rowBad=measured.rows.some((row)=>row.labelSpread>2||row.valueSpread>2)
          const bad=measured.missing||measured.leftDelta>2||rowBad||measured.belowDelta<0||measured.valueOverflow>1||measured.gridOverflow>1||measured.detailOverflow>1||measured.pageOverflow>1||!measured.notesHasNewline||measured.authorsHeight<28||measured.doiHeight<28||measured.projectHeight<28||measured.notesHeight<28
          layoutResults.push({role,width,theme,measured,bad})
          await page.screenshot({path:shots+'/'+layoutPrefix+'-'+role+'-'+width+'-'+theme+'.png'})
        }
      }
    }
    console.log('R49-MEASURE '+JSON.stringify(layoutResults.map((r)=>({role:r.role,width:r.width,theme:r.theme,leftDelta:r.measured.leftDelta,belowDelta:r.measured.belowDelta,rows:r.measured.rows,valueOverflow:r.measured.valueOverflow,gridOverflow:r.measured.gridOverflow,detailOverflow:r.measured.detailOverflow,pageOverflow:r.measured.pageOverflow,notesHasNewline:r.measured.notesHasNewline,cellWidths:r.measured.cellWidths,heights:{author:r.measured.authorsHeight,doi:r.measured.doiHeight,project:r.measured.projectHeight,notes:r.measured.notesHeight},offsets:r.measured.cells.map((c)=>({label:c.label,valueTop:c.valueTop,labelTop:c.labelTop,labelBottom:c.labelBottom}))}))))
    const layoutFailures=layoutResults.filter((r)=>r.bad).map((r)=>r.role+'/'+r.width+'/'+r.theme)
    assert.deepEqual(layoutFailures,[],'R49 layout failures: '+layoutFailures.join(', '))
    assert.ok(layoutResults.some((r)=>r.measured.rows.some((row)=>row.mixed)),'R49 mixed empty/value rows covered')
    await layoutStudent.close(); console.log('R49 student/teacher detail layout PASS')
  } finally { for(const b of browsers) await b.close() }
})().catch(e=>{console.error(e.stack);process.exitCode=1})
