import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { PersonalDiskUsage } from '../components/PersonalDiskUsage'
import type { HomeDiskUsage } from '../api/types'

const GiB = 1024 ** 3
const disk: HomeDiskUsage = {
  status: 'stale', observed_at: '2026-12-01T10:00:00Z',
  total_bytes: 2 * GiB, used_bytes: GiB, available_bytes: 900 * 1024 ** 2,
}
const show = (data: Partial<HomeDiskUsage> = {}, compact = false) =>
  <PersonalDiskUsage compact={compact} disk={{ ...disk, ...data }} capacity={100 * GiB} />

afterEach(cleanup)
describe('个人盘最近用量', () => {
  it('分别展示实验盘容量和文件个数余量，过期时不显示警告', () => {
    const sample: HomeDiskUsage = {
      ...disk, source: 'kubelet', status: 'fresh', files: 5000, free_files: 249, available_bytes: 1,
    }
    const page = render(<PersonalDiskUsage disk={sample} label="实验盘" />)
    expect(screen.getByRole('meter', { name: '实验盘使用量' })).toBeVisible()
    expect(screen.getByRole('status')).toHaveTextContent('实验盘可用空间不足')
    expect(screen.getByRole('status')).toHaveTextContent('可新建的文件数量不足')
    for (const change of [{ status: 'stale' as const }, { free_files: 5001 }, { observed_at: null }]) {
      page.rerender(<PersonalDiskUsage disk={{ ...sample, ...change }} label="实验盘" />)
      expect(screen.queryByRole('meter')).toBeNull()
      expect(screen.queryByRole('status')).toBeNull()
    }
  })
  it('停机后保留有日期的记录，不套用扩容后的容量或显示历史剩余量', () => {
    const page = render(show())
    expect(page.container).toHaveTextContent('上次已用 1 GiB')
    expect(page.container).toHaveTextContent(/测量于 .*18:00/)
    expect(page.container).not.toHaveTextContent(/可用|900|100 GiB/)
    expect(screen.queryByRole('meter')).toBeNull()
    page.rerender(show({}, true))
    expect(page.container.textContent).toBe('上次已用 1 GiB')
    page.rerender(show({ used_bytes: 0 }))
    expect(page.container).toHaveTextContent('上次已用 0 B')
  })
  it('有效的新数据可以显示实时可用空间和用量条', () => {
    const page = render(show({ status: 'fresh' }))
    expect(page.container).toHaveTextContent(/已用 1 GiB.*可用 900.0 MiB.*更新于/)
    expect(screen.getByRole('meter')).toHaveAttribute('max', String(2 * GiB))
    page.rerender(show({ status: 'fresh', available_bytes: 2 * GiB }))
    expect(page.container).not.toHaveTextContent('可用')
    page.rerender(show({ status: 'fresh', used_bytes: 0 }, true))
    expect(page.container.textContent).toBe('0 B / 100 GiB')
  })
  it('没有记录和无效记录都不当作零用量', () => {
    for (const invalid of [{ status: 'unavailable' as const }, { observed_at: null }, { observed_at: 'bad' },
      { used_bytes: null }, { used_bytes: -1 }, { used_bytes: 3 * GiB }]) {
      const page = render(show(invalid))
      expect(page.container.textContent).toBe('暂无用量记录')
      page.rerender(show(invalid, true))
      expect(page.container.textContent).toBe('容量 100 GiB')
      page.unmount()
    }
  })
})
