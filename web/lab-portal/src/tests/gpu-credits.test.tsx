import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import { GPUCredits, type CreditEntry, type CreditStatement } from '../api/credits'
import { ApiError, PortalTransport } from '../api/transport'
import { CreditPanel } from '../components/CreditPanel'
import { CreditEstimate } from '../components/CreditEstimate'
import { balance, estimate, points, shiftMonth } from '../lib/gpuCredits'

const api = vi.hoisted(() => ({ gpuCredits: { read: vi.fn(), add: vi.fn() } }))
vi.mock('../portal/PortalProvider', () => ({
  usePortal: () => ({ api, me: { subject: { coder_user_id: 'signed-in' } } }),
}))

const id = '88888888-4444-4444-8888-111111111111'
const sku = 'tesla-t4-16gb'
const totals = {
  card_seconds: 5400,
  used_point_seconds: 5400,
  held_point_seconds: 0,
  returned_point_seconds: 16200,
  waived_point_seconds: 0,
}
const entry: CreditEntry = {
  ...totals,
  cards: 2,
  gpu_type_id: sku,
  id,
  source: 'training',
  rate_version: 't4-v1',
  points_per_hour: 1,
  assigned_at: '2026-12-31T15:59:59Z',
  queue_seconds: 80,
  max_seconds: 10800,
  state: 'closed',
  outcome: 'completed',
  review: false,
}
const statement: CreditStatement = {
  ...totals,
  period: '2026-12',
  current_period: '2026-12',
  simulated: true,
  points_per_hour: { [sku]: 1 },
  monthly_credits: 20,
  extra_credits: 0,
  available_point_seconds: 66600,
  entry_count: 1,
  review_count: 0,
  items: [entry],
}
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const board = (admin = false, allowAddition = admin) =>
  render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <CreditPanel
        allowAddition={allowAddition}
        owner={admin ? id : undefined}
        username={admin ? 'tester' : undefined}
      />
    </MemoryRouter>,
  )

beforeEach(() => {
  vi.resetAllMocks()
  api.gpuCredits.read.mockResolvedValue(statement)
})
afterEach(cleanup)

describe('GPU 模拟积分', () => {
  it('双卡和选卡范围按分配数量估算，不把未知型号当成 T4', () => {
    const rates = { [sku]: 1, large: 3 }
    expect(estimate(rates, [sku], 2, 180)).toContain('6 分')
    expect(estimate(rates, [sku, 'large'], 2, 90)).toContain('3 至 9 分')
    expect(estimate(rates, [sku, 'missing'], 2, 90)).toContain('待确认')
    expect(estimate(rates, [sku], 2)).toBe('每小时 2 分')
    expect(estimate(rates, [sku], 1, 0)).toBe('')
    expect(points(1)).toContain('<0.01')
    expect(shiftMonth('2027-01', -1)).toBe('2026-12')
    expect(shiftMonth('2026-12', 1)).toBe('2027-01')
    expect(balance({ ...statement, available_point_seconds: -1800 })).toBe('超出 0.5 分')
  })

  it('对账发现月份不一致、余额不符或非模拟响应时拒绝显示', async () => {
    const http = new PortalTransport()
    const request = vi.spyOn(http, 'request')
    const client = new GPUCredits(http)
    for (const patch of [
      { period: '2026-11' },
      { simulated: false },
      { available_point_seconds: 0 },
      { entry_count: -1 },
      { items: [{ ...entry, cards: 0 }] },
      { items: [{ ...entry, queue_seconds: -1 }] },
      { items: [{ ...entry, id: 'untrusted' }] },
      { review_count: 2 },
    ]) {
      request.mockResolvedValueOnce({ ...statement, ...patch })
      await expect(client.read()).rejects.toThrow()
    }
    request.mockResolvedValueOnce(statement)
    expect(await client.read(id, '2026-12', 'page')).toEqual(statement)
    expect(request).toHaveBeenLastCalledWith('GET', '/admin/users/' + id + '/gpu-credits', {
      query: { period: '2026-12', cursor: 'page' },
    })
  })

  it('个人明细显示双卡 45 分钟消耗 1.5 分、释放 4.5 分，并能回到任务', async () => {
    board()
    await screen.findByText('可用 18.5 分')
    click('用量明细')
    const modal = within(screen.getByRole('dialog'))
    fireEvent.click(await modal.findByText(/独立训练 · Tesla T4/))
    expect(modal.getByText('运行 45 分钟')).toBeVisible()
    expect(modal.getByText('1.5 分')).toBeVisible()
    expect(modal.getByText('已释放预留 4.5 分')).toBeVisible()
    expect(modal.getByRole('link', { name: '查看任务' })).toHaveAttribute('href', '/training/' + id)
    expect(modal.queryByRole('button', { name: '本月追加' })).not.toBeInTheDocument()
    api.gpuCredits.read.mockResolvedValueOnce({ ...statement, period: '2026-11', items: [], entry_count: 0 })
    click('上月')
    await screen.findByText('当月没有用卡记录。')
    expect(api.gpuCredits.read).toHaveBeenLastCalledWith(undefined, '2026-11', undefined)
  })

  it('停用或毕业账号仍可查看明细，不能追加积分', async () => {
    board(true, false)
    fireEvent.click(await screen.findByRole('button', { name: '用量明细' }))
    await screen.findByText(/独立训练 · Tesla T4/)
    expect(screen.queryByRole('button', { name: '本月追加' })).not.toBeInTheDocument()
  })

  it('管理员追加后响应丢失时，重试相同申请，不能改值或转到其他月份', async () => {
    api.gpuCredits.add.mockRejectedValueOnce(
      new ApiError({ code: 'NETWORK', status: 0, uncertainWrite: true, message: 'offline' }),
    )
    board(true)
    fireEvent.click(await screen.findByRole('button', { name: '用量明细' }))
    fireEvent.click(await screen.findByRole('button', { name: '本月追加' }))
    fireEvent.change(screen.getByLabelText('追加积分'), { target: { value: '10' } })
    fireEvent.change(screen.getByLabelText('追加原因'), { target: { value: '项目验收' } })
    click('确认追加')
    await screen.findByText(/尚未确认追加结果/)
    expect(screen.getByLabelText('追加积分')).toBeDisabled()
    click('重试追加')
    await screen.findByText('2026-12 已追加 10 分。')
    expect(api.gpuCredits.add).toHaveBeenCalledTimes(2)
    expect(api.gpuCredits.add.mock.calls[0]).toEqual(api.gpuCredits.add.mock.calls[1])
    expect(api.gpuCredits.add).toHaveBeenCalledWith(id, {
      period: '2026-12',
      credits: 10,
      reason: '项目验收',
      request_id: expect.any(String),
    })
  })

  it('额度超出也能提交，改张数和时限不重复读取，账单失败不显示虚假额度', async () => {
    api.gpuCredits.read.mockResolvedValueOnce({ ...statement, available_point_seconds: -7200 })
    const view = render(<CreditEstimate models={[sku]} count={1} minutes={10} />)
    await screen.findByText(/超出 2 分，不影响提交/)
    view.rerender(<CreditEstimate models={[sku]} count={2} minutes={180} />)
    expect(screen.getByText(/约 6 分/)).toBeVisible()
    expect(api.gpuCredits.read).toHaveBeenCalledTimes(1)
    view.unmount()
    api.gpuCredits.read.mockRejectedValue(new Error('offline'))
    board()
    await waitFor(() => expect(screen.getByText('用量暂不可用')).toBeVisible())
    expect(screen.queryByText(/可用 0 分/)).not.toBeInTheDocument()
  })
})
