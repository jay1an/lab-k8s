// Synthetic GPU observations for the local browser suite. Never connect to
// a cluster or write these records to a database.
const assert = require('node:assert/strict')
const hour = 3600000
const day = 24 * hour
const today = '2026-12-30'
const now = Date.parse(today + 'T18:54:00+08:00')
const iso = (at) => new Date(at).toISOString()
const local = (at) => iso(at + 8 * hour).slice(0, 19) + '+08:00'

function series(grain, date, startup) {
  const count = { hour: 24, day: 14, week: 12, month: 12 }[grain]
  const end = Date.parse(date + 'T00:00:00Z')
  const anchor = new Date(end)
  function edge(i) {
    const offset = i - count + 1
    if (grain === 'hour') return end + i * hour - 8 * hour
    if (grain === 'day') return end + offset * day - 8 * hour
    if (grain === 'week') return end + (offset * 7 - ((anchor.getUTCDay() + 6) % 7)) * day - 8 * hour
    return Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth() + offset, 1) - 8 * hour
  }
  return Array.from({ length: count }, (_, i) => {
    const start = edge(i),
      finish = edge(i + 1)
    const capacity_ms = startup
      ? start <= now && now < finish
        ? 480000
        : 0
      : 4 * Math.max(0, Math.min(now, finish) - start)
    const measured_ms = startup
      ? capacity_ms
      : i === 5
        ? 0
        : i === 8
          ? Math.floor(capacity_ms * 0.76)
          : capacity_ms
    const util = [16, 42, 65, 51, 19, 34, 19, 44, 71, 54, 22, 37, 67, 46][i % 14]
    const occupied = [32, 64, 80, 71, 53, 71, 37, 61, 88, 83, 65, 50, 85, 79][i % 14]
    return {
      start: local(start),
      end: local(finish),
      capacity_ms,
      measured_ms,
      allocation_known_ms: measured_ms,
      assigned_ms: startup ? 0 : Math.round((occupied * measured_ms) / 100),
      utilization_percent: measured_ms ? (startup ? 0 : util) : null,
    }
  })
}

function sum(buckets) {
  const total = (key) => buckets.reduce((acc, b) => acc + b[key], 0)
  const weighted = buckets.reduce((acc, b) => acc + b.measured_ms * b.utilization_percent, 0)
  return {
    start: buckets[0].start,
    end: buckets.at(-1).end,
    capacity_ms: total('capacity_ms'),
    measured_ms: total('measured_ms'),
    allocation_known_ms: total('allocation_known_ms'),
    assigned_ms: total('assigned_ms'),
    utilization_percent: total('measured_ms') ? weighted / total('measured_ms') : null,
  }
}

function usage(selection) {
  if (!selection.assigned_ms) return []
  const current = Date.parse(selection.end) > now && Date.parse(selection.start) < now
  const at = Math.min(now, Date.parse(selection.end))
  const per = Math.min(hour * 1.75, Math.round(selection.assigned_ms * 0.12))
  const example = per >= hour / 3
  const latest = {
    start: iso(at - per),
    observed_until: iso(at),
    overlap_ms: per,
    node: 'lab-t4-02',
    devices: [0, 1],
    peak_utilization_percent: 3,
    peak_memory_bytes: 130 * 2 ** 20,
    current,
  }
  function user(username, display_name, source, part, util, mem, low) {
    const n = Math.floor(selection.assigned_ms * part)
    return {
      username,
      display_name,
      source,
      verification: false,
      assigned_ms: n,
      measured_ms: n,
      utilization_percent: util,
      low_compute_ms: Math.round(n * low),
      peak_memory_bytes: mem * 2 ** 20,
      quiet_count: 0,
      quiet_card_ms: 0,
      current_count: 0,
      longest: null,
      recent: [],
    }
  }
  return [
    {
      ...user('chen-y', '陈宇', 'workspace', 0.32, 9.2, 6400, 0.8),
      ...(example
        ? {
            quiet_count: 1,
            quiet_card_ms: 2 * per,
            current_count: Number(current),
            longest: latest,
            recent: [latest],
          }
        : {}),
    },
    user('lin-xy', '林晓雨', 'training', 0.38, 85.3, 12400, 0.02),
    user('zhou-an', '周安', 'training', 0.18, 74.5, 10240, 0.09),
    user('song-q', '宋晴', 'workspace', 0.1, 19.4, 8140, 0.4),
  ]
}

function gpuHistory(params, startup = false) {
  const grain = params.get('grain') || 'day',
    date = params.get('date') || today
  const buckets = series(grain, date, startup)
  const selected = params.get('focus')
  const selection = sum(selected ? buckets.filter((b) => b.start === selected) : buckets)
  return {
    as_of: iso(now + 8000),
    tracking_since: startup ? iso(now - 120000) : '2025-12-20T00:05:00Z',
    last_sample_at: iso(now),
    cards: 4,
    fresh_cards: 4,
    grain,
    date,
    today,
    first_date: startup ? today : '2025-12-20',
    previous_date: startup ? '' : local(Date.parse(buckets[0].start) - day).slice(0, 10),
    next_date: date === today ? '' : today,
    quiet_minutes: 20,
    low_percent: 5,
    low_bytes: 512 * 2 ** 20,
    buckets,
    selection,
    users: usage(selection),
  }
}

async function historyControls(page, capture, check, resetHistory) {
  const main = page.locator('.gpu-dashboard')
  await main.getByRole('link', { name: '历史趋势' }).click()
  const chart = main.locator('.gpu-plot')
  const measure = async () => {
    await check()
    const issues = await chart.evaluate((plot) => {
      const bad = []
      const ticks = Array.from(plot.querySelectorAll('.gpu-gridline span'))
      if (ticks.length !== 5 || ticks.some((t) => t.getBoundingClientRect().height > 24))
        bad.push('wrapped percent')
      const labels = Array.from(plot.querySelectorAll('.gpu-axis span')).filter(
        (x) => getComputedStyle(x).visibility === 'visible',
      )
      let right = 0
      const box = plot.closest('section').getBoundingClientRect()
      for (const item of labels) {
        const r = document.createRange()
        r.selectNodeContents(item)
        const label = r.getBoundingClientRect()
        if (
          label.left < right + 2 ||
          label.right > box.right ||
          label.top < plot.getBoundingClientRect().bottom
        )
          bad.push(item.textContent)
        right = label.right
      }
      if (labels.length < 3) bad.push('missing axis')
      return bad
    })
    assert.deepEqual(issues, [])
  }
  const usage = main.locator('.gpu-usage')
  const click = (name) => main.getByRole('button', { name, exact: true }).click()
  await chart.waitFor()
  await usage.getByText('陈宇').waitFor()
  await click('查看 chen-y 工作区的低负载记录')
  await usage.getByText(/lab-t4-02 · #0、#1/).waitFor()
  await page.mouse.move(0, 0)
  await page.evaluate(() => window.scrollTo(0, 0))
  await capture('gpu-history')
  await measure()
  const segments = await chart.locator('svg path').getAttribute('d')
  assert.equal(segments.split('M').length, 3, 'never draw a line through a gap')
  await usage.getByLabel('筛选占卡记录').selectOption('quiet')
  assert.equal(await usage.locator('.gpu-use').count(), 1)
  await usage.getByLabel('筛选占卡记录').selectOption('all')
  await usage.getByRole('searchbox').fill('LIN-XY')
  assert.equal(await usage.locator('.gpu-use').count(), 1)
  await usage.getByRole('searchbox').clear()
  const target = chart.getByRole('button').nth(8)
  await target.focus()
  await target.press('Enter')
  await main.getByText(/取消选择/).waitFor()
  assert.equal(await usage.locator('.gpu-use').getByText('最近仍低负载', { exact: true }).count(), 0)
  await main.getByText(/取消选择/).click()
  await main.getByText('选择时段查看占卡明细').waitFor()
  for (const [label, size, grain] of [
    ['按周', 12, 'week'],
    ['按月', 12, 'month'],
    ['按小时', 24, 'hour'],
    ['按天', 14, 'day'],
  ]) {
    await click(label)
    await page.locator('.gpu-plot[data-grain=' + grain + ']').waitFor()
    assert.equal(await chart.getByRole('button').count(), size)
    await measure()
  }
  await click('上一时段')
  await main.getByText('回到今天').waitFor()
  await check()
  await click('回到今天')
  await main.getByText('回到今天').waitFor({ state: 'detached' })
  await main.getByLabel('选择日期').fill('2026-12-02')
  await main.getByText('回到今天').waitFor()
  await main.getByLabel('明细时段').selectOption({ index: 1 })
  await main.getByText(/取消选择/).waitFor()
  await click('回到今天')
  await main.getByText('回到今天').waitFor({ state: 'detached' })
  resetHistory()
  await click('刷新')
  await main.getByText('此段尚未开始记录').waitFor()
  await main.getByText('所选时段没有观测到显卡分配').waitFor()
  assert.equal(await chart.locator('.gpu-column').count(), 1)
  assert.equal(await chart.locator('.gpu-gap').count(), 13)
  assert.equal(await usage.locator('.gpu-use').count(), 0)
  await measure()
  await page.evaluate(() => window.scrollTo(0, 0))
  await capture('gpu-first-day')
  await main.getByRole('link', { name: '实况与积分' }).click()
  await main.locator('.gpu-person').first().waitFor()
}
module.exports = { gpuHistory, historyControls }
