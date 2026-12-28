import { workspaceGrant } from './workspaceGrant'
import { readyRequestButton } from './readyRequestButton'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import student from '../fixtures/me/me-basic.json'

const state = vi.hoisted(() => ({ api: {} as Record<string, unknown> }))
vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  createPortalApi: async () => state.api,
  readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
}))
vi.mock('../api/coderSession', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api/coderSession')>()),
  sameSiteCoder: () => true,
}))

const pool = 'gpu-standard'
const type = 'tesla-t4-16gb'
const record = {
  pool,
  id: 'in-review',
  subject_id: student.subject.coder_user_id,
  status: 'PENDING',
  spec: { gpu_standard: 2 },
  gpu_scope: 'tier_extra',
  duration_seconds: 21600,
  created_at: new Date().toISOString(),
}

function open(base: number, overrides: Record<string, unknown> = {}) {
  const me = structuredClone(student)
  me.usage.limits.gpu_standard = base
  me.usage.effective.gpu_standard = base
  const model = {
    type_id: type,
    product_name: 'Tesla T4',
    tier: 'standard',
    whole_card: true,
    schedulable: true,
    mixed_card_node: false,
    capacity_known: true,
    total: 4,
    available: 4,
    max_single_node: 2,
  }
  const image = {
    template_slug: 'lab-gpu-t4',
    template_version_id: 'v1',
    pool,
    default: true,
    jupyter: true,
    environment: 'pytorch',
    label: 'GPU · PyTorch',
    gpu_type_ids: [type],
    max_gpu_cards: 2,
  }
  const authorization = {
    pool,
    base_cards: base,
    account_limit_cards: base,
    effective_limit_cards: base,
    extra_cards: 0,
    remaining_cards: base,
    account_used_cards: 0,
    account_reserved_cards: 0,
  }
  const send = vi.fn(async () => record)
  const list = vi.fn(async () => ({ items: [] as (typeof record)[] }))
  state.api = {
    getMe: async () => me,
    setCsrfToken: vi.fn(),
    getMeta: vi.fn(),
    listGPUTypes: async () => ({ items: [model], tiers: { standard: { total: 4, capacity_known: true } } }),
    listWorkspaceImages: async () => ({ items: [image] }),
    getGpuAuthorizations: async () => ({ pools: { [pool]: authorization }, items: [] }),
    listMyRequests: list,
    createRequest: send,
    ...overrides,
  }
  window.history.replaceState({}, '', '/lab/workspaces/new?pool=' + pool)
  render(<App />)
  return { me, model, image, authorization, list, send }
}

afterEach(cleanup)

describe('从工作区申请 GPU', () => {
  it('限定授权引导回到原工作区，不显示重复申请', async () => {
    const { me, list } = open(0)
    Object.assign(me, { grants: [workspaceGrant({ workspace_id: 'original' })] })
    await screen.findByText('当前授权仅限原工作区')
    expect(screen.getByRole('link', { name: '查看工作区' })).toHaveAttribute('href', '/lab/workspaces')
    expect(screen.queryByRole('link', { name: /申请 .* 张/ })).toBeNull()
    expect(list).not.toHaveBeenCalled()
  })

  it.each(['REVOKED', 'SCHEDULED'])('可重新申请已经撤销或过期的计划授权 %s', async (state) => {
    const { me, send } = open(0)
    const offset = state === 'REVOKED' ? 3600 : -7200
    const when = (seconds: number) => new Date(Date.now() + seconds * 1000).toISOString()
    Object.assign(me, {
      grants: [
        {
          ...record,
          state,
          uses_consumed: 0,
          spec: { pool, gpu_scope: 'tier_extra', max_spec: { gpu_standard: 1 }, max_uses: 1, max_concurrent: 1 },
          valid_from: when(offset),
          valid_until: when(offset + 3600),
          revoked_at: state === 'REVOKED' ? when(-60) : null,
        },
      ],
    })
    await screen.findByRole('link', { name: '申请 1 张 GPU' })
    expect(screen.queryByText('授权尚未生效')).toBeNull()
    expect(send).not.toHaveBeenCalled()
  })

  it.each([0, 1])('基础 %i 张，选双卡时只申请差额，返回后保留配置', async (base) => {
    const { send } = open(base)
    const count = await screen.findByLabelText('整卡数量')
    const name = screen.getByLabelText('工作区名称')
    fireEvent.change(name, { target: { value: 'my-study' } })
    expect(count).toBeEnabled()
    if (base) expect(screen.getByRole('button', { name: '创建并启动' })).toBeEnabled()
    expect(screen.getByRole('option', { name: '2 张（需申请）' })).toBeEnabled()
    fireEvent.change(count, { target: { value: '2' } })
    expect(screen.queryByRole('button', { name: '创建并启动' })).toBeNull()
    expect(screen.queryByRole('link', { name: '在 Coder 中创建' })).toBeNull()
    const apply = await screen.findByRole('link', { name: base ? '再申请 1 张 GPU' : '申请 2 张 GPU' })
    fireEvent.click(apply)
    const reason = await screen.findByLabelText(/申请用途/)
    expect(screen.getByLabelText('整卡数量')).toHaveValue(2 - base)
    expect(window.location.search).toBe('?pool=' + pool)
    fireEvent.change(reason, { target: { value: '调试并行训练' } })
    fireEvent.click(await readyRequestButton())
    await screen.findByText('申请已提交')
    expect(send).toHaveBeenCalledOnce()
    expect(send.mock.calls[0]).toContainEqual(
      expect.objectContaining({ pool, gpu_count: 2 - base, gpu_scope: 'tier_extra' }),
    )
    fireEvent.click(screen.getByRole('link', { name: '返回创建工作区' }))
    expect(await screen.findByLabelText('整卡数量')).toHaveValue('2')
    expect(screen.getByLabelText('工作区名称')).toHaveValue('my-study')
  })

  it('待审批时只有查看入口，换卡数也不重复申请', async () => {
    const { list, send } = open(0)
    list.mockResolvedValue({ items: [record] })
    const pending = await screen.findByRole('link', { name: '查看申请' })
    fireEvent.change(screen.getByLabelText('整卡数量'), { target: { value: '2' } })
    expect(pending).toHaveAttribute('href', '/lab/requests/in-review')
    expect(screen.queryByRole('link', { name: /申请 .* 张/ })).toBeNull()
    expect(send).not.toHaveBeenCalled()
  })

  it('不把已用或预留的额度当成可以追加的基础额度', async () => {
    const { authorization, list } = open(2)
    authorization.account_reserved_cards = 1
    authorization.remaining_cards = 1
    expect(await screen.findByRole('button', { name: '创建并启动' })).toBeEnabled()
    expect(screen.queryByRole('option', { name: /^2 张/ })).toBeNull()
    expect(list).not.toHaveBeenCalled()
  })

  it.each(['ACTIVE', 'SCHEDULED'])('已有 %s 工作区授权时不引导重复申请', async (state) => {
    const { me, list } = open(1)
    Object.assign(me, { grants: [{ state, spec: { pool, gpu_scope: 'tier_extra' } }] })
    expect(await screen.findByRole('button', { name: '创建并启动' })).toBeEnabled()
    expect(screen.queryByRole('option', { name: /^2 张/ })).toBeNull()
    expect(list).not.toHaveBeenCalled()
  })

  it('单次训练授权不阻碍申请工作区额度，硬件和模板均限制卡数', async () => {
    const { me, image, model } = open(0)
    Object.assign(me, { grants: [{ state: 'ACTIVE', spec: { pool, gpu_scope: 'training' } }] })
    model.max_single_node = 4
    image.max_gpu_cards = 1
    await screen.findByRole('link', { name: '申请 1 张 GPU' })
    expect(screen.queryByRole('option', { name: /^2 张/ })).toBeNull()
    expect(screen.queryByRole('button', { name: '创建并启动' })).toBeNull()
  })

  it('查询记录时可编辑用途，但键盘和按钮均不能提交重复申请', async () => {
    const { list, send } = open(0)
    const apply = await screen.findByRole('link', { name: '申请 1 张 GPU' })
    let finish!: (value: { items: (typeof record)[] }) => void
    list.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve
        }),
    )
    fireEvent.click(apply)
    const field = await screen.findByLabelText(/申请用途/)
    fireEvent.change(field, { target: { value: '双卡调试' } })
    expect(screen.getByRole('button', { name: '提交申请' })).toBeDisabled()
    fireEvent.submit(field.closest('form')!)
    expect(send).not.toHaveBeenCalled()
    finish({ items: [record] })
    await screen.findByRole('link', { name: '查看申请' })
    expect(screen.queryByRole('button', { name: '提交申请' })).toBeNull()
  })

  it('确认申请记录前不能发送，查询失败可重试', async () => {
    const { list, send } = open(0)
    const link = await screen.findByRole('link', { name: '申请 1 张 GPU' })
    list.mockRejectedValueOnce(new Error('offline'))
    fireEvent.click(link)
    const retry = await screen.findByRole('button', { name: /重试/ })
    expect(screen.queryByRole('button', { name: '提交申请' })).toBeNull()
    fireEvent.click(retry)
    await waitFor(() => expect(screen.getByRole('button', { name: '提交申请' })).toBeEnabled())
    expect(send).not.toHaveBeenCalled()
  })
})
