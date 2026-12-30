import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import { AdminGPUPage } from '../pages/admin/AdminGPUPage'
import { GPUCredits } from '../api/credits'
import type { GPUHistory, HistoryBucket, HistorySpan } from '../api/gpuHistory'
import { ApiError, PortalTransport } from '../api/transport'
import {
  allocation,
  axisLabel,
  bucketStatus,
  cardDuration,
  coverage,
  pct,
  rangeLabel,
} from '../lib/gpuHistory'

const portal = vi.hoisted(() => ({
  me: { subject: { coder_user_id: 'admin', is_admin: true, status: 'active' } },
  api: { gpuCredits: { history: vi.fn(), activity: vi.fn(), overview: vi.fn() } },
}))
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => portal }))
const reader = portal.api.gpuCredits

const midnight = (d: number) => '2026-11-' + String(d).padStart(2, '0') + 'T00:00:00+08:00'
const empty = (d: number): HistoryBucket => ({
  start: midnight(d),
  end: midnight(d + 1),
  capacity_ms: 0,
  measured_ms: 0,
  assigned_ms: 0,
  allocation_known_ms: 0,
  utilization_percent: null,
})

function example(): GPUHistory {
  const buckets = Array.from({ length: 14 }, (_, i) => empty(i + 1))
  const hour = 3600000
  const last = {
    ...empty(14),
    capacity_ms: 4 * hour,
    measured_ms: 3 * hour,
    assigned_ms: 2 * hour,
    allocation_known_ms: 4 * hour,
    utilization_percent: 0,
  }
  buckets[13] = last
  const span: HistorySpan = {
    node: 'node-01',
    devices: [0, 1],
    start: '2026-11-14T00:30:00+08:00',
    observed_until: '2026-11-14T01:00:00+08:00',
    overlap_ms: hour / 2,
    peak_utilization_percent: 0,
    peak_memory_bytes: 0,
    current: true,
  }
  return {
    grain: 'day',
    date: '2026-11-14',
    today: '2026-11-14',
    first_date: '2026-11-14',
    previous_date: '',
    next_date: '',
    cards: 4,
    fresh_cards: 4,
    tracking_since: midnight(14),
    as_of: '2026-11-14T01:00:10+08:00',
    last_sample_at: span.observed_until,
    quiet_minutes: 20,
    low_percent: 5,
    low_bytes: 512 * 2 ** 20,
    buckets,
    selection: { ...last, start: midnight(1) },
    users: [
      {
        username: 'sample-a',
        display_name: '测试同学',
        verification: true,
        source: 'workspace',
        assigned_ms: 2 * hour,
        measured_ms: 2 * hour,
        utilization_percent: 0,
        low_compute_ms: 2 * hour,
        peak_memory_bytes: 0,
        quiet_count: 1,
        quiet_card_ms: hour,
        current_count: 1,
        longest: span,
        recent: [span],
      },
    ],
  }
}

function page() {
  return (
    <MemoryRouter
      initialEntries={['/admin/gpu?view=history']}
      future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
    >
      <AdminGPUPage />
    </MemoryRouter>
  )
}
beforeEach(() => {
  vi.resetAllMocks()
  Object.assign(portal.me.subject, { coder_user_id: 'admin', is_admin: true, status: 'active' })
  reader.history.mockResolvedValue(example())
})
afterEach(cleanup)

describe('管理员的 GPU 历史', () => {
  it('只在管理员打开历史页时加载历史，不重复读取实况和用户账单', async () => {
    portal.me.subject.is_admin = false
    const app = render(page())
    expect(reader.history).not.toHaveBeenCalled()
    portal.me.subject.is_admin = true
    app.rerender(page())
    await screen.findByText('测试同学')
    expect(reader.history).toHaveBeenCalledExactlyOnceWith({ grain: 'day' })
    expect(reader.activity).not.toHaveBeenCalled()
    expect(reader.overview).not.toHaveBeenCalled()
    expect(screen.getAllByText('0%').length).toBeGreaterThan(0)
    expect(screen.getByText('此段尚未开始记录')).toBeInTheDocument()
    expect(
      screen.getByRole('group', { name: '利用率与分配率' }).querySelectorAll('.gpu-column'),
    ).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: /查看 sample-a/ }))
    await screen.findByText(/node-01/)
    reader.history.mockRejectedValueOnce(
      new ApiError({ code: 'ACCESS_DENIED', status: 403, message: 'denied' }),
    )
    fireEvent.click(screen.getByRole('button', { name: '刷新' }))
    await screen.findByText(/检查管理员权限/)
    expect(screen.queryByText('测试同学')).toBeNull()
    expect(screen.queryByText(/node-01/)).toBeNull()
  })

  it('切换账号立即清理名单，网络错误不伪装成空闲', async () => {
    const app = render(page())
    await screen.findByText('测试同学')
    portal.me.subject.coder_user_id = 'next-admin'
    reader.history.mockRejectedValueOnce(new Error('network'))
    app.rerender(page())
    expect(screen.queryByText('测试同学')).toBeNull()
    await screen.findByText(/暂时无法读取历史用量/)
    expect(screen.queryByText(/没有观测到显卡分配/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    await screen.findByText('测试同学')
  })

  it('分配状态不全时单列记录覆盖率，不影响计算读数', async () => {
    const v = example()
    v.selection.allocation_known_ms = v.selection.capacity_ms / 2
    v.buckets[13].allocation_known_ms = v.selection.allocation_known_ms
    reader.history.mockResolvedValueOnce(v)
    render(page())
    await screen.findByText('分配记录覆盖率 50%')
    expect(screen.getByText('采样覆盖率').nextElementSibling).toHaveTextContent('75%')
    expect(screen.getByText('显卡分配率').nextElementSibling).toHaveTextContent('100%')
  })

  it('按选中时段查询，固定日期并清除其他时段的结果', async () => {
    const v = example()
    reader.history
      .mockResolvedValueOnce(v)
      .mockResolvedValueOnce({ ...v, selection: v.buckets[13], users: [] })
    render(page())
    await screen.findByText('测试同学')
    const chart = within(screen.getByRole('group', { name: '利用率与分配率' }))
    fireEvent.click(chart.getAllByRole('button')[13])
    await screen.findByText(/取消选择/)
    expect(reader.history).toHaveBeenLastCalledWith({ grain: 'day', date: v.date, focus: midnight(14) })
    expect(screen.queryByText('测试同学')).toBeNull()
    expect(screen.getByText(/暂时无法确认/)).toBeInTheDocument()
  })

  it('缺测、零计算和高分配是独立的读数，时间按实验室时区', () => {
    const v = example(),
      b = v.buckets[13]
    expect(coverage(b)).toBe(75)
    expect(allocation(b)).toBe(50)
    expect(pct(b.utilization_percent)).toBe('0%')
    expect(pct(coverage(empty(2)))).toBe('—')
    expect(pct(0.003)).toBe('<0.1%')
    expect(cardDuration(1800000)).toBe('30 卡分钟')
    expect(bucketStatus(v, empty(2))).toBe('记录开始前')
    expect(axisLabel(b, 'hour')).toBe('00时')
    expect(rangeLabel({ ...b, start: '2026-11-14T15:00:00Z' }, 'hour')).toBe('11/14 23:00 – 24:00')
    expect(
      rangeLabel({ ...b, start: '2026-12-28T00:00:00+08:00', end: '2027-01-04T00:00:00+08:00' }, 'week'),
    ).toBe('2026/12/28 – 2027/01/03')
  })

  it('最早可查日期的跨夜记录只累计保留期内的时间，仍验证原始连续时长', async () => {
    const v = example()
    v.tracking_since = midnight(1)
    v.today = '2027-12-18'
    v.as_of = v.today + 'T10:00:00+08:00'
    const user = v.users[0]
    user.current_count = 0
    const span = user.longest!
    span.current = false
    span.start = '2026-11-13T23:50:00+08:00'
    span.observed_until = '2026-11-14T00:30:00+08:00'
    const http = new PortalTransport()
    vi.spyOn(http, 'request').mockResolvedValue(v)
    const api = new GPUCredits(http)
    const q = { grain: 'day' as const, date: v.date }
    await expect(api.history(q)).resolves.toMatchObject({ users: [{ longest: { overlap_ms: 1800000 } }] })
    expect(bucketStatus(v, v.buckets[12])).toBe('已过保留期')
    reader.history.mockResolvedValue(v)
    render(page())
    await screen.findByText('此段已过保留期')
    fireEvent.click(screen.getByRole('button', { name: /查看 sample-a/ }))
    expect(screen.getByText(/所选时段内 30/)).toBeInTheDocument()
    span.overlap_ms += 600000
    await expect(api.history(q)).rejects.toThrow()
  })

  it('拒绝缺测填零、分段冲突、无效阈值和不完整的区间证据', async () => {
    const http = new PortalTransport()
    const request = vi.spyOn(http, 'request')
    const api = new GPUCredits(http)
    request.mockResolvedValueOnce(example())
    await expect(api.history({ grain: 'day' })).resolves.toMatchObject({ fresh_cards: 4 })
    const invalid: ((v: GPUHistory) => void)[] = [
      (v) => {
        v.buckets[3].utilization_percent = 0
      },
      (v) => {
        v.buckets[2].end = midnight(5)
      },
      (v) => {
        v.selection.capacity_ms++
      },
      (v) => {
        v.users[0].quiet_card_ms *= 3
      },
      (v) => {
        v.users[0].longest!.peak_memory_bytes = 512 * 2 ** 20
      },
      (v) => {
        v.users[0].recent[0].devices = [1, 1]
      },
      (v) => {
        v.users[0].recent[0].overlap_ms++
      },
      (v) => {
        v.users[0].longest = null
      },
      (v) => {
        v.quiet_minutes = 0
      },
    ]
    for (const mutate of invalid) {
      const data = example()
      mutate(data)
      request.mockResolvedValueOnce(data)
      await expect(api.history({ grain: 'day' })).rejects.toThrow()
    }
  })
})
