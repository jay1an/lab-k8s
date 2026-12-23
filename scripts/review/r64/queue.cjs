const assert=require('node:assert/strict')

// Only the registered disposable QA CPU workspace can receive this stop.
// Browser flow verifies that opening and dismissing the dialog sends nothing.
module.exports=({host,name,queue,mode,preview})=>{
  assert.equal(mode,'ok')
  const {owner,wid,version}=queue
  assert.equal(owner,'5453e237-fd55-41db-9610-4eb255ae3283')
  assert(/^r58-[a-f0-9]{10}$/.test(name))
  assert(/^[0-9a-f-]{36}$/.test(wid))
  const url=host+'/api/v2/workspaces/'+wid+'/builds'
  let armed='', sent=false
  const allowed=(req,u,created)=>{
    if(!armed||sent||armed!==created||u.href!==url||req.method()!=='POST')return false
    assert(!!req.headers()['x-csrf-token'])
    assert.deepEqual(req.postDataJSON(),{transition:'stop'})
    sent=true
    return true
  }
  const stop=async(page,id)=>{
    await page.getByText('排队中',{exact:true}).waitFor({timeout:65000})
    await page.getByText(/正在等待 CPU 额度/).waitFor()
    const row=page.getByRole('region',{name:'占用额度的工作区'}).getByRole('article')
    await row.getByText(name,{exact:true}).waitFor()
    const target=new URL(await row.getByRole('link').getAttribute('href'),host)
    assert.equal(target.href,host+'/lab/workspaces?selected='+wid)
    const stopButton=row.getByRole('button',{name:'停止工作区',exact:true})
    const dialog=page.getByRole('dialog',{name:'停止工作区'})
    await stopButton.click()
    await dialog.waitFor()
    await page.keyboard.press('Escape')
    await dialog.waitFor({state:'hidden'})
    assert.equal(sent,false)
    await page.screenshot({path:'target/r64/'+(preview?'preview':'live')+'-queued.png',fullPage:true})
    await stopButton.click()
    await dialog.getByText(name,{exact:true}).waitFor()
    const response=page.waitForResponse(r=>r.url()===url&&r.request().method()==='POST')
    armed=id
    await dialog.getByRole('button',{name:'确认停止'}).click()
    const res=await response
    assert.equal(res.status(),201)
    const build=await res.json()
    assert.equal(build.workspace_id,wid)
    assert.equal(build.workspace_owner_id,owner)
    assert.equal(build.workspace_name,name)
    assert.equal(build.template_version_id,version)
    assert.equal(build.transition,'stop')
    assert(sent)
    assert.equal(page.url(),host+'/lab/training/'+id)
    console.log('PASS queue, cancel stop, then confirm one QA workspace stop in task detail')
  }
  return {allowed,stop}
}
