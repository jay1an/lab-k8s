const assert = require('node:assert/strict')
const { launchPreview } = require('./launch.cjs')
const { portalPage } = require('./portal.cjs')
const { setup } = require('./student.cjs')
const [dist, out] = process.argv.slice(2)

function history() {
  const student = setup()
  const at = (i, added = 0) => new Date(Date.now() - i * 3600_000 - 1800_000 + added).toISOString()
  const runs = Array.from({ length: 26 }, (_, i) => {
    const id = crypto.randomUUID()
    return {
      ...student.job,
      id,
      output: 'LabRuns/' + id,
      created_at: at(i),
      started_at: at(i, 23000),
      finished_at: at(i, 533000 + i * 2000),
      spec: {
        ...student.job.spec,
        project: i % 3 === 1 ? 'projects/计算机视觉/同一条很长的项目路径/分类实验' : 'projects/图像识别',
        args: ['--epochs', '90', '--batch-size', '32', '--lr=0.00' + (i + 1)],
      },
      ...(i % 7 === 2 ? { status: 'failed', reason: 'script_error', exit_code: 1 } : {}),
    }
  })
  const respond = async (method, key, request, params) => {
    assert.equal(method, 'GET')
    if (key === '/training/jobs') {
      assert.equal(params.get('limit'), '20')
      return {
        json:
          params.get('cursor') === 'older'
            ? { items: runs.slice(20), next_cursor: null }
            : { items: runs.slice(0, 20), next_cursor: 'older' },
      }
    }
    if (key.startsWith('/training/jobs/')) {
      const row = runs.find((job) => job.id === key.split('/').at(-1))
      assert.ok(row)
      return {
        json: {
          ...row,
          log_tail: Array.from(
            { length: 80 },
            (_, i) => 'epoch ' + (i + 1) + '  loss = ' + (0.6 / (i + 1)).toFixed(4),
          ).join('\n'),
        },
      }
    }
    return student.respond(method, key)
  }
  return { runs, respond }
}

async function check(browser, width, scheme) {
  const { runs, respond } = history()
  const { page, open, capture, close } = await portalPage(browser, { dist, out, width, scheme, respond })
  try {
    await open('/training')
    const row = (i) => page.locator('#task-' + runs[i].id)
    await row(0).waitFor()
    await capture('history')
    await page.screenshot({ path: require('node:path').join(out, 'first-' + width + '.png') })
    // Keyboard focus and pointer targets must keep the independent result action
    // separate from opening the log, even in the narrowest grid.
    const result = row(0)
      .locator('..')
      .getByRole('link', { name: /在网盘查看结果/ })
    assert.equal(await result.getAttribute('target'), '_blank')
    await page.evaluate(() => {
      document.addEventListener(
        'click',
        (event) => {
          event.preventDefault()
          window.clicked = event.target.closest('a')?.href
        },
        { once: true, capture: true },
      )
    })
    await result.click()
    const target = new URL(await page.evaluate(() => window.clicked))
    assert.equal(target.origin, 'https://cloud.lab.apple1ab.site')
    assert.equal(target.pathname, '/apps/user_oidc/login/1')
    assert.equal(
      target.searchParams.get('redirectUrl'),
      '/apps/files/files?dir=' + encodeURIComponent('/训练结果/' + runs[0].id),
    )
    assert.ok(page.url().endsWith('/lab/training'))
    console.log('list', width, await page.evaluate(() => document.documentElement.scrollHeight))
    await row(0).locator('..').getByRole('link', {name:/整理文件/}).click()
    await page.getByRole('heading', {name:'本次任务目录'}).waitFor()
    assert.equal(await page.locator('#files > div:first-child code').innerText(), '~/LabRuns/' + runs[0].id + '/')
    await capture('organize')
    await page.locator('.task-back').click()
    await row(16).evaluate((el) => el.scrollIntoView({ block: 'center' }))
    const offset = (await row(16).boundingBox()).y
    await row(16).click()
    const log = page.getByRole('region', { name: '运行日志' }).locator('pre')
    await log.waitFor()
    console.log('detail scroll', await page.evaluate(() => [scrollY, document.documentElement.scrollHeight]))
    await capture('history-detail')
    assert.equal(await log.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight < 2), true)
    await page.locator('.task-back').click()
    await row(16).waitFor()
    const resumed = await row(16).boundingBox()
    console.log('back', width, offset, resumed.y)
    assert.ok(Math.abs(offset - resumed.y) < 3, 'lost list position after reading log')
    assert.ok(await row(16).evaluate((el) => el === document.activeElement))
    const search = page.getByRole('searchbox', { name: '搜索任务' })
    await search.fill('0.0023')
    await row(22).waitFor()
    await capture('history-hit')
    assert.equal(await row(22).locator('mark').first().textContent(), '0.0023')
    const visible = await row(22)
      .locator('mark')
      .first()
      .evaluate((mark) => {
        const rect = mark.getBoundingClientRect()
        const field = mark.closest('.task-file').getBoundingClientRect()
        return (
          mark.scrollWidth <= mark.clientWidth && rect.left >= field.left - 1 && rect.right <= field.right + 1
        )
      })
    assert.ok(visible, 'match clipped in narrow column')
    await row(22).click()
    await log.waitFor()
    await page.goBack()
    await row(22).waitFor()
    assert.equal(await search.inputValue(), '0.0023')
    assert.ok(!page.url().includes('0.0023'))
    const clear = page.getByRole('button', { name: '清空搜索' })
    assert.ok(await clear.locator('svg').isVisible())
    await clear.click()
    await row(0).waitFor()
    assert.equal(await search.inputValue(), '')
    assert.ok(!JSON.stringify(await page.evaluate(() => window.history.state)).includes('0.0023'))
    assert.ok(!(await page.evaluate(() => JSON.stringify([sessionStorage, localStorage]).includes('0.0023'))))
    console.log('PASS history', width)
  } finally {
    await close()
  }
}
async function queue(browser, width, scheme) {
  const { job, values, respond } = setup()
  const now = Date.now()
  const at = minutes => new Date(now + minutes * 60_000).toISOString()
  const waiting = {
    id: job.id,
    output: job.output,
    spec: { ...job.spec, project: 'projects/图像分类', script: 'train_ddp.py', launcher: 'torchrun',
      node_count: 2, gpu_count: 4, cpu: 4, memory_gib: 16, training_grant_id: crypto.randomUUID() },
    created_at: at(-20), queued_at: at(-17), updated_at: at(-1),
    status: 'queued', reason: 'waiting_for_gpu',
    queue_expires_at: at(1420), approval_expires_at: at(40),
    queue_shortfall: { cards: 1, cpu: 0, memory_gib: 0 },
  }
  values['/training/jobs/' + job.id] = waiting
  const { page, open, capture, close } = await portalPage(browser, { dist, out, width, scheme, respond })
  try {
    await open('/training/' + job.id)
    const panel = page.getByRole('region', { name: '排队信息' })
    await panel.getByText('两台机器各需 2 张卡，还缺 1 张显卡。').waitFor()
    assert.equal(await panel.locator('time').count(), 2)
    assert.equal(await page.getByRole('region', { name: '运行日志' }).count(), 0)
    assert.ok(await page.getByRole('button', { name: '取消任务' }).isEnabled())
    await capture('task-queue')
  } finally {
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    await check(browser, 390, 'light')
    await check(browser, 768, 'dark')
    await check(browser, 1024, 'light')
    await check(browser, 1360, 'light')
    await check(browser, 320, 'dark')
    await queue(browser, 320, 'dark')
    await queue(browser, 390, 'light')
    await queue(browser, 1360, 'light')
  } finally {
    await browser.close()
  }
}
main().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
