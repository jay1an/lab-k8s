import { readyRequestButton } from './readyRequestButton'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import observed from '../fixtures/r13-observed-state.json'

const state = vi.hoisted(() => ({ api: null as any, body: null as any }))
vi.mock('../api', async () => {
  const actual = await vi.importActual<typeof import('../api')>('../api')
  return {
    ...actual,
    createPortalApi: vi.fn(async () => state.api),
    readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
  }
})
import App from '../App'

const base = observed.admin_users.find((u) => u.subject.username === 'r8-admin')!
const me = {
  ...base,
  subject: { ...base.subject, tier: 'basic' },
  csrf_token: 'qa',
  grants: [],
  pools: [{ id: 'gpu-standard', open: true, requires_approval_for: ['basic'], max_lease_seconds: 86400 }],
  home: { ...base.home, status: 'READY', quota: { ...base.home.quota, configured: true } },
  usage: {
    limits: { cpu_millicores: 8000, memory_bytes: 16 * 1024 ** 3 },
    usage: { cpu_millicores: 0, memory_bytes: 0 },
    reserved: { cpu_millicores: 0, memory_bytes: 0 },
    effective: { cpu_millicores: 8000, memory_bytes: 16 * 1024 ** 3 },
    usage_source: 'ledger',
  },
}
beforeEach(() => {
  window.history.replaceState({}, '', '/lab/requests/new?pool=gpu-standard')
  state.body = null
  state.api = {
    getMe: vi.fn(async () => me),
    setCsrfToken: vi.fn(),
    getMeta: vi.fn(),
    listMyRequests: vi.fn(async () => ({ items: [] })),
    createRequest: vi.fn(async (body: any) => {
      state.body = body
      return {
        id: 'req-1',
        status: 'pending',
        gpu_scope: 'tier_extra',
        spec: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: body.gpu_count ?? 1, gpu_premium: 0 },
        pool: body.pool,
        duration_seconds: body.duration_seconds,
        created_at: '2026-12-06T00:00:00Z',
        updated_at: '2026-12-06T00:00:00Z',
      }
    }),
  }
})
afterEach(cleanup)

describe('R38 按等级申请 GPU', () => {
  it('按等级申请整卡，不指定型号、CPU 或内存', async () => {
    let complete!: (page: { items: never[] }) => void
    state.api.listMyRequests.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          complete = resolve
        }),
    )
    render(<App />)
    await screen.findByRole('heading', { name: '新建申请' })
    expect(screen.queryByLabelText(/GPU 型号/)).not.toBeInTheDocument()
    expect(screen.getByLabelText('整卡数量')).toHaveValue(1)
    fireEvent.change(screen.getByLabelText('整卡数量'), { target: { value: '2' } })
    expect(screen.queryByLabelText(/^CPU 上限|CPU/)).not.toBeInTheDocument()
    expect(screen.getByText(/申请额外 GPU/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: 'tier request' } })
    const checking = screen.getByRole('button', { name: '提交申请' })
    expect(checking).toBeDisabled()
    fireEvent.click(checking)
    expect(state.api.createRequest).not.toHaveBeenCalled()
    complete({ items: [] })
    fireEvent.click(await readyRequestButton())
    await screen.findByText('申请已提交')
    expect(state.api.createRequest).toHaveBeenCalledTimes(1)
    expect(state.body.gpu_tier).toBe('standard')
    expect(state.body.gpu_count).toBe(2)
    expect(state.body.gpu).toBeUndefined()
    expect(state.body.spec).toBeUndefined()
    expect(screen.getByText(/额外 2 张/)).toBeInTheDocument()
  })

  it('申请 4 张时原值送达，摘要显示 4 张', async () => {
    state.api.getMe.mockResolvedValue({ ...me, grants: [], subject: { ...me.subject, tier: 'basic' } })
    render(<App />)
    await screen.findByText('申请额外 GPU')
    fireEvent.change(screen.getByLabelText('整卡数量'), { target: { value: '4' } })
    fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: 'four cards' } })
    fireEvent.click(await readyRequestButton())
    await screen.findByText('申请已提交')
    expect(state.body.gpu_count).toBe(4)
    expect(screen.getByText(/额外 4 张/)).toBeInTheDocument()
  })

  it('按全部可调度卡数扣除基础额度，繁忙和单机限制不会缩小共享额度', async () => {
    state.api.getMe.mockResolvedValue({
      ...me,
      usage: { ...me.usage, limits: { ...me.usage.limits, gpu_standard: 1, max_workspaces: 2 } },
    })
    state.api.listGPUTypes = async () => ({
      items: [{ max_single_node: 0 }],
      tiers: { standard: { capacity_known: true, total: 4, available: 0 } },
    })
    render(<App />)
    await screen.findByText('最多可额外申请 3 张')
    const count = screen.getByLabelText('整卡数量')
    expect(count).toHaveAttribute('max', '3')
    const submit = await readyRequestButton()
    fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: '共享额度' } })
    fireEvent.change(count, { target: { value: '4' } })
    fireEvent.click(submit)
    expect(state.api.createRequest).not.toHaveBeenCalled()
    fireEvent.change(count, { target: { value: '3' } })
    expect(screen.getByRole('button', { name: '增加一张' })).toBeDisabled()
    fireEvent.click(submit)
    await screen.findByText('申请已提交')
    expect(state.body.gpu_count).toBe(3)
  })

  it('单次训练与工作区分开的账号按模板和工作区数量限制额外卡数', async () => {
    state.api.getMe.mockResolvedValue({
      ...me,
      training_allowance: { standard_cards: 1, max_minutes: 480 },
      usage: { ...me.usage, limits: { ...me.usage.limits, gpu_standard: 0, max_workspaces: 1 } },
    })
    state.api.listGPUTypes = async () => ({
      items: [],
      tiers: { standard: { capacity_known: true, total: 8 } },
    })
    state.api.listWorkspaceImages = async () => ({
      items: [
        { pool: 'gpu-standard', max_gpu_cards: 2 },
        { pool: 'gpu-premium', max_gpu_cards: 8 },
      ],
    })
    render(<App />)
    await screen.findByText('最多可额外申请 2 张')
    expect(screen.getByLabelText('整卡数量')).toHaveAttribute('max', '2')
  })

  it('容量未知时不将可申请数量当成零', async () => {
    state.api.listGPUTypes = async () => ({
      items: [],
      tiers: { standard: { capacity_known: false, total: 0 } },
    })
    render(<App />)
    const input = await screen.findByLabelText('整卡数量')
    expect(input).toHaveAttribute('max', '16')
    expect(screen.queryByText(/最多可额外申请/)).not.toBeInTheDocument()
  })

  it('CPU 表单仍保留 vCPU/内存', async () => {
    window.history.replaceState({}, '', '/lab/requests/new?pool=cpu')
    state.api.getMe.mockResolvedValue({
      ...me,
      pools: [{ id: 'cpu', open: true, requires_approval_for: [], max_lease_seconds: 86400 }],
    })
    render(<App />)
    await screen.findByText('CPU 池无需审批')
    expect(screen.getByText(/账号资源占用/)).toBeInTheDocument()
  })
})
