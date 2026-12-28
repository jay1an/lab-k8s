import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { Home, HomeDiskUsage, HomeQuota } from '../api/types'
import { homeUsage, hasReadyHome, homeTargetReached } from '../lib/homeDisk'
import { HomeCard } from '../components/HomeCard'
import { PersonalDiskUsage } from '../components/PersonalDiskUsage'
import data from '../fixtures/r21/home-longhorn-ready.json'

const gib = 1024 ** 3
const ready = data as unknown as Home
const old: HomeDiskUsage = {
  status: 'stale',
  observed_at: '2026-12-01T10:00:00Z',
  total_bytes: 2 * gib,
  used_bytes: gib,
  available_bytes: gib,
}
const recent: HomeQuota = {
  configured: true,
  usage_status: 'fresh',
  used_bytes: 2 * gib,
  usage_observed_at: '2026-12-03T10:00:00Z',
  hard_limit_bytes: 100 * gib,
}

afterEach(cleanup)
describe('个人盘状态和读数', () => {
  it('首次配置只显示目标，不把尚未分配的盘描述成故障', () => {
    const home: Home = {
      ...ready,
      status: 'PROVISIONING',
      quota: { configured: false, hard_limit_bytes: null, enforce: 'unknown' },
      disk_usage: { status: 'unavailable' },
      storage_location: { status: 'unavailable', kind: 'longhorn', nodes: [] },
    }
    const view = render(<HomeCard isAdmin embedded home={home} limitBytes={50 * gib} />)
    expect(screen.getByText('50 GiB')).toBeVisible()
    expect(view.container).not.toHaveTextContent(/未获取|未知|不可用|无法获取|NAS|0 B|尚未确认|暂未采集/)
    expect(hasReadyHome(home)).toBe(false)
    expect(hasReadyHome({ ...home, status: 'READY' })).toBe(false)
  })
  it('同一份数据在管理员详情和个人盘页面都优先使用最新有效用量', () => {
    const view = render(
      <HomeCard isAdmin embedded home={{ ...ready, quota: recent, disk_usage: old }} limitBytes={100 * gib} />,
    )
    expect(screen.getByText('2 GiB')).toBeVisible()
    expect(view.container).not.toHaveTextContent(/历史|可用 1 GiB/)
    view.rerender(<PersonalDiskUsage disk={old} quota={recent} />)
    expect(screen.getByText('2 GiB')).toBeVisible()
    expect(view.container).not.toHaveTextContent(/上次|可用/)
    expect(screen.queryByRole('meter')).toBeNull()
  })
  it('拒绝无效读数，真实零值保留，可用量与使用量不能超过样本总量', () => {
    for (const used of [-1, NaN, 1.5, Number.POSITIVE_INFINITY, 3 * gib]) {
      expect(homeUsage({ ...old, used_bytes: used })).toBeNull()
    }
    expect(homeUsage({ ...old, status: 'fresh', used_bytes: 0 })?.used).toBe(0)
    expect(homeUsage({ ...old, status: 'fresh', available_bytes: 2 * gib })?.available).toBeNull()
    expect(homeUsage({ ...old, observed_at: null })).toBeNull()
    expect(homeUsage(undefined, { ...recent, usage_status: 'unavailable' })).toBeNull()
  })
  it('多个过期读数选时间较近的，仍不能判断为当前可用', () => {
    const later = { ...recent, usage_status: 'stale' as const }
    expect(homeUsage(old, later)).toMatchObject({ used: 2 * gib, status: 'stale', available: null })
    expect(homeUsage(old, { ...later, usage_observed_at: '2026-11-01T10:00:00Z' })?.used).toBe(gib)
  })
  it('已可使用和扩容已经完成是两个不同条件', () => {
    const home: Home = { ...ready, status: 'READY', quota: recent }
    expect(hasReadyHome(home)).toBe(true)
    expect(homeTargetReached(home, 120 * gib)).toBe(false)
    expect(homeTargetReached(home, 100 * gib)).toBe(true)
    expect(homeTargetReached({ ...home, status: 'FAILED' }, 100 * gib)).toBe(false)
  })
})
