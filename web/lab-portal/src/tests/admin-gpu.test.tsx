import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import {
  GPUCredits,
  type CreditMember,
  type CreditOverview,
  type GPUActivity,
  type LiveNode,
} from '../api/credits'
import { ApiError, PortalTransport } from '../api/transport'
import { AdminGPUPage } from '../pages/admin/AdminGPUPage'
import { clusterReading, cohortUsage, isStudent, selectMembers } from '../lib/adminGPU'
import { GiB } from '../lib/resourceUnits'

const portal = vi.hoisted(() => ({
  me: { subject: { coder_user_id: 'admin', is_admin: true, status: 'active' } },
  api: { gpuCredits: { activity: vi.fn(), overview: vi.fn(), read: vi.fn() } },
}))
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => portal }))
const api = portal.api.gpuCredits
const clock = (offset = 0) => new Date(Date.now() + offset * 1000).toISOString()

function member(index: number, options: Partial<CreditMember> = {}): CreditMember {
  const row = {
    coder_user_id: '88888888-4444-4444-8888-' + String(index).padStart(12, '0'),
    username: 'learner-' + index,
    display_name: '同学' + index,
    status: 'active' as const,
    academic_role: 'student' as const,
    is_admin: false,
    verification: false,
    monthly_credits: 60,
    extra_credits: 0,
    used_point_seconds: 3,
    card_seconds: 3,
    training_card_seconds: 1,
    training_count: 1,
    open_count: 0,
    review_count: 0,
    held_point_seconds: 0,
    waived_point_seconds: 0,
    returned_point_seconds: 0,
    entry_count: 2,
    available_point_seconds: 0,
    ...options,
  }
  row.available_point_seconds =
    (row.monthly_credits + row.extra_credits) * 3600 - row.used_point_seconds - row.held_point_seconds
  return row
}

function overview(items: CreditMember[] = [member(1)]): CreditOverview {
  return {
    as_of: clock(),
    tracking_since: '2026-12-30T05:00:00Z',
    current_period: '2026-12',
    period: '2026-12',
    simulated: true,
    items,
    pending_students: [],
  }
}

function activity(overrides: Partial<LiveNode> = {}): GPUActivity {
  const as_of = clock()
  const node: LiveNode = {
    name: 'node-a',
    state: 'ready',
    allocatable: 2,
    allocated: 1,
    sample_at: as_of,
    sample_until: clock(50),
    allocations_until: clock(60),
    assignment_until: clock(30),
    complete: true,
    devices: [
      {
        index: 0,
        model: 'Tesla T4',
        utilization_percent: 90,
        memory_total_bytes: 15 * GiB,
        memory_used_bytes: 8 * GiB,
        allocation: 'allocated',
        occupant: { username: 'worker', display_name: '占用账号', source: 'training' },
      },
      {
        index: 1,
        model: 'Tesla T4',
        utilization_percent: 0,
        memory_total_bytes: 15 * GiB,
        memory_used_bytes: 0,
        allocation: 'unallocated',
      },
    ],
    ...overrides,
  }
  return {
    as_of,
    cluster: { fresh_until: clock(70), nodes: [node] },
    queue: [
      {
        username: 'queue',
        display_name: '排队账号',
        cards: 2,
        queued_at: clock(-90),
        reason: 'waiting_for_node',
      },
    ],
  }
}

function board() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AdminGPUPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.resetAllMocks()
  Object.assign(portal.me.subject, { is_admin: true, status: 'active' })
  api.overview.mockResolvedValue(overview())
  api.activity.mockResolvedValue(activity())
})
afterEach(cleanup)

describe('管理员 GPU 用量', () => {
  it('对没有管理员权限和已停用的账号都不发出请求', () => {
    for (const subject of [
      { is_admin: false, status: 'active' },
      { is_admin: true, status: 'suspended' },
    ]) {
      Object.assign(portal.me.subject, subject)
      const app = board()
      expect(screen.getByText(/检查管理员权限/)).toBeInTheDocument()
      app.unmount()
    }
    expect(api.overview).not.toHaveBeenCalled()
    expect(api.activity).not.toHaveBeenCalled()
  })

  it.each(['overview', 'activity'] as const)('读取 %s 时权限被收回，清除名单、实况和弹窗', async (key) => {
    api.read.mockReturnValue(new Promise(() => {}))
    board()
    await screen.findByText('占用账号')
    fireEvent.click(await screen.findByRole('button', { name: '查看 learner-1 的积分明细' }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    api[key].mockRejectedValueOnce(new ApiError({ code: 'ACCESS_DENIED', status: 403, message: 'denied' }))
    fireEvent.click(screen.getByRole('button', { name: '刷新', hidden: true }))
    await screen.findByText(/检查管理员权限/)
    expect(screen.queryByText('同学1')).toBeNull()
    expect(screen.queryByText('占用账号')).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('采集不可用时继续显示排队和月账单，不能报为零张卡', async () => {
    api.activity.mockResolvedValue({ ...activity(), cluster: null })
    board()
    await screen.findByText('集群读数暂不可用')
    expect(screen.getByText(/等待同机资源/)).toBeInTheDocument()
    expect(screen.getByText('同学1')).toBeInTheDocument()
    expect(screen.queryByText('空闲')).toBeNull()
    expect(screen.getByRole('button', { name: '上月' })).toBeDisabled()
    expect(screen.getByText('12月30日起记账')).toBeInTheDocument()
  })

  it('历史筛选和分页始终从完整名单计算合计，待登录学生不获得虚构用量', async () => {
    const items = Array.from({ length: 16 }, (_, i) => member(i))
    const v = overview(items)
    v.pending_students.push({ username: 'pending', display_name: '未登录同学' })
    api.overview.mockResolvedValue(v)
    board()
    const list = within(await screen.findByRole('list', { name: '账号积分' }))
    expect(list.getAllByRole('listitem')).toHaveLength(15)
    fireEvent.click(screen.getByRole('button', { name: '下一页' }))
    expect(list.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByText('16 / 16 人用卡')).toBeInTheDocument()
    expect(screen.getByText(/待首次登录/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('搜索姓名或账号'), { target: { value: 'learner-14' } })
    expect(list.getByText('同学14')).toBeInTheDocument()
    expect(screen.queryByText(/待首次登录/)).toBeNull()
    expect(screen.getByText('16 / 16 人用卡')).toBeInTheDocument()
    expect(api.overview).toHaveBeenCalledTimes(1)
    expect(api.read).not.toHaveBeenCalled()
  })

  it('合计先加秒数，超额只看实际用量和追加额度，双重身份计入学生', () => {
    const items = [
      member(1, { monthly_credits: 0, extra_credits: 1, held_point_seconds: 3600 }),
      member(2, { monthly_credits: 0, academic_role: 'both', review_count: 1 }),
      member(3, { academic_role: 'teacher' }),
      member(4, { verification: true }),
    ]
    const students = items.filter((v) => isStudent(v) && !v.verification)
    expect(cohortUsage(students)).toMatchObject({
      used: 6,
      held: 3600,
      training: 2,
      workspaces: 4,
      over: 1,
      active: 2,
      review: 1,
    })
    expect(selectMembers(items, '', 'over', 'used')).toEqual([items[1]])
    expect(selectMembers(items, '  Learner-2 ', 'review', 'name')).toEqual([items[1]])
    expect(selectMembers(items, '', 'all', 'balance')[0]).toBe(items[0])
  })

  it('分配、持有者和设备采样可独立过期，缺一张卡就不推算全集群均值', () => {
    const live = activity()
    const read = (seconds: number) => clusterReading(live, Date.parse(live.as_of) + seconds * 1000)
    expect(read(0)).toMatchObject({ capacity: 2, allocated: 1, utilization: 45, memory: '8 / 30 GiB' })
    expect(read(0)?.nodes[0].assigned).toBe(true)
    expect(read(30)?.nodes[0].assigned).toBe(false)
    expect(read(50)).toMatchObject({ allocated: 1, utilization: null, memory: '—' })
    expect(read(60)?.allocated).toBeNull()
    expect(read(70)).toBeNull()
    const partial = activity({ allocatable: 3 })
    expect(clusterReading(partial, Date.now())).toMatchObject({
      capacity: 3,
      allocated: 1,
      utilization: null,
      memory: '—',
    })
  })

  it('持有者过期时不沿用上一次的姓名，也不把已分配设备显示为空闲', async () => {
    api.activity.mockResolvedValue(activity({ assignment_until: clock(-1) }))
    board()
    expect(await screen.findAllByText('分配待确认')).toHaveLength(2)
    expect(screen.queryByText('占用账号')).toBeNull()
    expect(screen.queryByText('空闲')).toBeNull()
    expect(screen.getByText('45%')).toBeInTheDocument()
  })

  it('拒绝错误月份、重复账号、金额错误和不完整的设备读数', async () => {
    const http = new PortalTransport()
    const request = vi.spyOn(http, 'request')
    const reader = new GPUCredits(http)
    for (const v of [
      { ...overview(), period: '2026-11' },
      { ...overview(), simulated: false },
      overview([member(1), member(1)]),
      overview([{ ...member(2), available_point_seconds: 0 }]),
      overview([member(3, { training_card_seconds: 4 })]),
    ]) {
      request.mockResolvedValueOnce(v)
      await expect(reader.overview()).rejects.toThrow()
    }
    const repeated = activity()
    repeated.cluster!.nodes[0].devices[1].index = 0
    for (const v of [
      repeated,
      activity({ state: 'invalid' as LiveNode['state'] }),
      activity({ sample_until: 'invalid' }),
    ]) {
      request.mockResolvedValueOnce(v)
      await expect(reader.activity()).rejects.toThrow()
    }
  })
})
