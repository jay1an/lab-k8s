const assert=require('node:assert/strict')
const path=require('node:path')

// A change in system theme while a task remains open must recolor inherited
// text as well as panels. Log only computed colors, never commands or logs.
async function checkTheme(page,scheme){
  await page.emulateMedia({colorScheme:scheme})
  await page.waitForFunction(s=>document.documentElement.dataset.theme===s,scheme)
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true)))))
  const colors=await page.evaluate(()=>{
    const style=sel=>getComputedStyle(document.querySelector(sel))
    const fg=sel=>style(sel).color
    return {label:style('html').getPropertyValue('--text').trim(),body:fg('body'),
      h1:fg('main h1'),dd:fg('.task-info dd'),code:fg('.task-command code'),bg:style('.task-sheet').backgroundColor}
  })
  const rgb=v=>v.match(/\d+/g).slice(0,3).map(n=>Number(n))
  const l=v=>rgb(v).reduce((a,ch,i)=>{
    const t=ch/255
    return a+(t<=.04045?t/12.92:((t+.055)/1.055)**2.4)*[.2126,.7152,.0722][i]
  },.05)
  for(const key of ['h1','dd','code']){
    const ratio=l(colors[key])/l(colors.bg)
    assert(Math.max(ratio,1/ratio)>4.5,scheme+' '+key+' '+JSON.stringify(colors))
  }
}

async function flow(page,{folder,width,dark}){
  const rows=page.locator('.task-line[href]')
  await rows.first().waitFor()
  const ids=()=>rows.evaluateAll(els=>els.map(el=>el.pathname))
  const initial=await ids()
  const older=page.getByRole('button',{name:'加载更早的任务'})
  if(await older.count()){
    await older.click()
    await rows.nth(initial.length).waitFor()
    const next=await ids()
    assert.equal(new Set(next).size,next.length)
    assert.deepEqual(next.slice(0,initial.length),initial)
    console.log('PASS older tasks',initial.length,next.length)
  }
  const filter=async(name,value)=>{
    const select=page.locator('.task-select')
    if(await select.isVisible())await select.selectOption(value)
    else await page.getByRole('group',{name:'任务状态'}).getByRole('button',{name,exact:true}).click()
  }
  await filter('失败或超时','failed')
  assert(await rows.count())
  await filter('已完成','succeeded')
  const project=await rows.first().locator('strong').textContent()
  const search=page.getByRole('searchbox',{name:'搜索任务'})
  await search.fill('no-qa-task-expected')
  await page.getByText('没有符合条件的任务',{exact:true}).waitFor()
  await search.fill(project)
  assert(await rows.count())
  await rows.first().click()
  await page.locator('.task-command code').waitFor()
  const primary=dark?'dark':'light',other=dark?'light':'dark'
  for(const scheme of [primary,other,primary])await checkTheme(page,scheme)
  if(folder)await page.screenshot({path:path.join(folder,'jobdetail-'+width+'.png'),fullPage:true})
  if(await page.getByRole('button',{name:'用 CPU 查看',exact:true}).count())
    await require('../r65/resume.cjs').cancel(page,folder&&path.join(folder,'resume-'+width+'.png'))
  await page.locator('.task-back').click()
  await page.getByRole('link',{name:'新建任务'}).click()
  await page.getByRole('button',{name:'复用参数'}).click()
  const dialog=page.getByRole('dialog',{name:'复用任务参数'})
  await dialog.waitFor()
  const row=dialog.locator('.task-recent button').first()
  await row.waitFor()
  assert(await dialog.evaluate(e=>e.scrollWidth<=e.clientWidth+1))
  if(folder)await page.screenshot({path:path.join(folder,'reuse-'+width+'.png')})
  const name=await row.locator('strong').textContent(),command=await row.locator('.task-file > span').textContent()
  await row.click()
  await dialog.waitFor({state:'hidden'})
  assert.equal(await page.getByLabel('项目目录',{exact:true}).inputValue(),name)
  assert.equal(await page.getByLabel('运行命令',{exact:true}).inputValue(),command)
  assert.equal(new URL(page.url()).pathname,'/lab/training/new')
  console.log('PASS filter, search, detail, two theme switches and reuse without submission')
}
module.exports={checkTheme,flow}
