// Serve only the compiled static assets locally. All API calls, including
// the CSRF-protected creation request, go to the disposable service itself.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { launchPreview } = require('../local/browser/launch.cjs')
const { coder, owner, api, dist, student } = JSON.parse(fs.readFileSync(0,'utf8'))

async function main() {
  for (const url of [coder, api]) assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)
  const browser = await launchPreview({loopback:true})
  let step = 'isolated owner login'
  try {
    const context = await browser.newContext({locale:'zh-CN',serviceWorkers:'block'})
    const login = await context.request.post(coder+'/api/v2/users/login',{data:owner,maxRedirects:0})
    assert.equal(login.status(),201)
    const self = await context.request.get(api+'/api/v2/lab/platform/me',{maxRedirects:0})
    assert.equal(self.status(),200)
    assert.equal((await self.json()).subject.is_admin,true)
    const page = await context.newPage()
    page.setDefaultTimeout(10000)
    await page.route('**/*', route => {
      const req = route.request()
      const {origin, pathname} = new URL(req.url())
      if (origin !== api) return route.abort()
      if (pathname.startsWith('/api/v2/lab/platform/')) return route.continue()
      if (req.method() === 'GET' && pathname === '/lab/admin/users')
        return route.fulfill({path:path.join(dist,'index.html')})
      if (req.method() === 'GET' && /^\/lab\/assets\/[\w.-]+\.(css|js|svg|woff2)$/.test(pathname))
        return route.fulfill({path:path.join(dist,pathname.slice(5))})
      return route.abort()
    })
    page.on('response', r => {
      if (r.status()>=400) console.error('local request',r.request().method(),new URL(r.url()).pathname,r.status())
    })
    step = 'real administrator form'
    await page.goto(api+'/lab/admin/users')
    await page.getByRole('button',{name:'新建账号',exact:true}).click()
    const modal = page.getByRole('dialog',{name:'新建账号'})
    assert.equal(await modal.locator('input[type=email]').count(),0)
    await modal.getByLabel('账号',{exact:true}).fill(student.username)
    await modal.locator('#initial-password').fill(student.password)
    step = 'create student'
    const sent = page.waitForResponse(r=>r.request().method()==='POST'
      && r.url()===api+'/api/v2/lab/platform/admin/members')
    await modal.getByRole('button',{name:'创建账号',exact:true}).click()
    const response = await sent
    assert.equal(response.status(),201)
    assert.equal((await response.json()).stage,'waiting')
    await page.getByText('待进入门户',{exact:true}).waitFor()
    assert(!(await page.locator('body').innerText()).includes(student.password))
    console.log('PASS compiled portal, admin cookie and CSRF, student number and initial password only')
  } catch (error) {
    console.error('Isolated create failed at',step,error.code || error.name)
    process.exitCode = 1
  } finally {
    await browser.close()
  }
}

main().catch(() => { process.exitCode = 1 })
