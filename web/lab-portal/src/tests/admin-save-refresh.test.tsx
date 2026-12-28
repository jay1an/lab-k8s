import { cleanup, fireEvent, render, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import observed from '../fixtures/r13-observed-state.json'

const state = vi.hoisted(() => ({ api: null as any }))
vi.mock('../api', async () => {
  const actual = await vi.importActual<typeof import('../api')>('../api')
  return {
    ...actual,
    createPortalApi: vi.fn(async () => state.api),
    readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
  }
})
import App from '../App'
import { ApiError } from '../api/client'

const member = {
  ...observed.admin_users.find((u) => u.subject.username === 'r8-member')!,
  settings_revision: 'first',
}
const admin = observed.admin_users.find((u) => u.subject.username === 'r8-admin')!
const me = {
  ...admin,
  subject: { ...admin.subject, is_admin: true },
  csrf_token: 'qa-only',
  pools: [],
  grants: [],
}
const normalized = {
  ...member,
  settings_revision: 'new',
  limits: { ...member.limits, cpu_millicores: 12500, memory_bytes: 32 * 1024 ** 3, home_bytes: 50 * 1024 ** 3 },
  home: { ...member.home, status: 'NOT_CONFIGURED' },
}

beforeEach(() => {
  window.history.replaceState({}, '', import.meta.env.BASE_URL + 'admin/users/' + member.subject.coder_user_id)
})
afterEach(() => cleanup())

describe('真实保存后刷新显示服务端归一化值', () => {
  it('保存额度后重新读取成员详情并显示归一化结果', async () => {
    const adminGetUser = vi.fn().mockResolvedValueOnce(member).mockResolvedValue(normalized)
    const adminUpdateUser = vi.fn(async () => normalized)
    state.api = {
      getMe: vi.fn(async () => me),
      setCsrfToken: vi.fn(),
      adminGetUser,
      adminUpdateUser,
      getMeta: vi.fn(async () => ({ service: 'lab-policy', contract_version: '1.1.0', policy_version: 'test' })),
    }
    const view = render(<App />)
    try {
      const reason = await view.findByLabelText(/变更原因/)
      const cpu = document.querySelector('input[type=number]') as HTMLInputElement
      fireEvent.change(cpu, { target: { value: '12' } })
      fireEvent.change(reason, { target: { value: 'normalize this' } })
      fireEvent.click(document.querySelector('button.btn-primary') as HTMLButtonElement)
      await waitFor(() => expect(adminUpdateUser).toHaveBeenCalledTimes(1))
      await waitFor(() => expect(adminGetUser.mock.calls.length).toBeGreaterThanOrEqual(2))
      await waitFor(() =>
        expect((document.querySelector('input[type=number]') as HTMLInputElement).value).toBe('12.5'),
      )
      expect(view.getByLabelText(/变更原因/)).toHaveValue('')
    } finally {
      view.unmount()
    }
  })
})

describe('管理员只提交有意修改的字段', () => {
  const editor = async () => {
    state.api = {
      getMe: vi.fn(async () => me),
      setCsrfToken: vi.fn(),
      getMeta: vi.fn(),
      adminGetUser: vi.fn(async () => member),
      adminUpdateUser: vi.fn(async () => member),
    }
    const view = render(<App />)
    const fields = await view.findByText('账号与额度设置')
    if (!fields.closest('details')?.open) fireEvent.click(fields)
    const reason = view.getByLabelText(/变更原因/)
    expect(reason).toBeVisible()
    fireEvent.change(reason, { target: { value: '测试修改' } })
    return view
  }
  it('停用前可取消，只调整状态时不覆盖额度', async () => {
    const view = await editor()
    fireEvent.change(view.getByLabelText(/门户账号状态/), { target: { value: 'suspended' } })
    const save = view.getByRole('button', { name: '保存额度' })
    fireEvent.click(save)
    const modal = await view.findByRole('dialog')
    expect(modal).toHaveTextContent(member.subject.username)
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
    fireEvent.click(view.getByRole('button', { name: '返回' }))
    expect(view.queryByRole('dialog')).toBeNull()
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
    fireEvent.click(save)
    fireEvent.click(await view.findByRole('button', { name: '确认停用' }))
    await waitFor(() => expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1))
    expect(state.api.adminUpdateUser.mock.calls[0][1]).toEqual({
      expected_revision: 'first',
      status: 'suspended',
      reason: '测试修改',
    })
  })
  it('仅提交预算，保留未编辑的字段，不虚构账号状态调整', async () => {
    const view = await editor()
    fireEvent.change(view.getByLabelText(/CPU 上限/), { target: { value: '1.25' } })
    fireEvent.click(view.getByRole('button', { name: '保存额度' }))
    await waitFor(() => expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1))
    expect(state.api.adminUpdateUser.mock.calls[0][1]).toEqual({
      expected_revision: 'first',
      limits: { cpu_millicores: 1250 },
      reason: '测试修改',
    })
  })
  it.each([
    [/标准 GPU 上限/, '0.5'],
    [/并发工作区数/, '-1'],
    [/个人磁盘容量/, '100.0001'],
  ])('拒绝无效的数值 %s', async (field, value) => {
    const view = await editor()
    fireEvent.change(view.getByLabelText(field), { target: { value } })
    fireEvent.click(view.getByRole('button', { name: '保存额度' }))
    await view.findByRole('alert')
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
  })
  it('刷新遇到别处更新的预算时，保留未保存草稿但不允许直接覆盖', async () => {
    const view = await editor()
    fireEvent.change(view.getByLabelText(/CPU 上限/), { target: { value: '4' } })
    state.api.adminGetUser.mockResolvedValue(normalized)
    fireEvent.click(view.getByRole('button', { name: '刷新成员' }))
    await view.findByText('成员设置已更新')
    expect(view.getByLabelText(/CPU 上限/)).toHaveValue(4)
    expect(view.getByRole('button', { name: '保存额度' })).toBeDisabled()
    fireEvent.click(view.getByRole('button', { name: '载入新设置' }))
    expect(view.getByLabelText(/CPU 上限/)).toHaveValue(12.5)
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
  })

  it('数据库在提交时发现同一个字段已变，展示新旧值并禁止一键覆盖', async () => {
    const view = await editor()
    const cpu = view.getByLabelText(/CPU 上限/)
    fireEvent.change(cpu, { target: { value: '4' } })
    const latest = { ...member, settings_revision: 'other', limits: { ...member.limits, cpu_millicores: 6500 } }
    state.api.adminGetUser.mockResolvedValue(latest)
    state.api.adminUpdateUser.mockRejectedValueOnce(
      new ApiError({ status: 409, code: 'CONFLICT', message: 'stale', details: { reason: 'settings_changed' } }),
    )
    fireEvent.click(view.getByRole('button', { name: '保存额度' }))
    await view.findByText(/CPU 上限.*→ 6.5/)
    expect(cpu).toHaveValue(4)
    expect(view.getByLabelText(/变更原因/)).toHaveValue('测试修改')
    expect(view.getByRole('button', { name: '保存额度' })).toBeDisabled()
    expect(view.queryByRole('button', { name: '保留我的修改' })).toBeNull()
    fireEvent.click(view.getByRole('button', { name: '载入新设置' }))
    expect(cpu).toHaveValue(6.5)
    expect(view.getByLabelText(/变更原因/)).toHaveValue('')
    expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1)
  })
  it('当前额度改在别处时能保留输入，仍需明确保存并带上新版标记', async () => {
    const view = await editor()
    fireEvent.change(view.getByLabelText(/CPU 上限/), { target: { value: '3.5' } })
    state.api.adminGetUser.mockResolvedValue({
      ...member,
      settings_revision: 'fresh',
      limits: { ...member.limits, memory_bytes: 128 * 1024 ** 3 },
    })
    fireEvent.click(view.getByRole('button', { name: '刷新成员' }))
    await view.findByText(/内存上限.*→ 128/)
    fireEvent.click(view.getByRole('button', { name: '保留我的修改' }))
    expect(view.getByLabelText(/CPU 上限/)).toHaveValue(3.5)
    expect(view.getByLabelText(/内存上限/)).toHaveValue(128)
    expect(view.getByLabelText(/变更原因/)).toHaveValue('测试修改')
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
    fireEvent.click(view.getByRole('button', { name: '保存额度' }))
    await waitFor(() => expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1))
    expect(state.api.adminUpdateUser.mock.calls[0][1]).toEqual({
      expected_revision: 'fresh',
      limits: { cpu_millicores: 3500 },
      reason: '测试修改',
    })
  })
  it('停用确认时成员权限被改动，关闭确认框，绝不替管理员再次提交', async () => {
    const view = await editor()
    fireEvent.change(view.getByLabelText(/门户账号状态/), { target: { value: 'suspended' } })
    fireEvent.click(view.getByRole('button', { name: '保存额度' }))
    state.api.adminGetUser.mockResolvedValue({
      ...member,
      settings_revision: 'new-authority',
      gpu_access_managed: true,
    })
    state.api.adminUpdateUser.mockRejectedValueOnce(
      new ApiError({ status: 409, code: 'CONFLICT', message: 'stale', details: { reason: 'settings_changed' } }),
    )
    fireEvent.click(await view.findByRole('button', { name: '确认停用' }))
    await view.findByText('账号或权限已变更')
    expect(view.queryByRole('dialog')).toBeNull()
    expect(view.queryByRole('button', { name: '保留我的修改' })).toBeNull()
    expect(view.getByRole('button', { name: '保存额度' })).toBeDisabled()
    expect(view.queryByLabelText(/标准 GPU 上限/)).toBeNull()
    expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1)
  })
  it('旧接口缺少设置版本时保持只读，重新读取成功后恢复编辑', async () => {
    const view = await editor()
    state.api.adminGetUser.mockResolvedValueOnce({ ...member, settings_revision: undefined })
    fireEvent.click(view.getByRole('button', { name: '刷新成员' }))
    await view.findByText('需要重新读取成员设置')
    expect(view.getByRole('button', { name: '保存额度' })).toBeDisabled()
    fireEvent.click(view.getByRole('button', { name: '重新读取' }))
    await waitFor(() => expect(view.getByRole('button', { name: '保存额度' })).not.toBeDisabled())
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
  })

  it('响应丢失后重试原样保存用同一请求号，修改草稿后要用新请求号', async () => {
    const view = await editor()
    const save = view.getByRole('button', { name: '保存额度' })
    const cpu = view.getByLabelText(/CPU 上限/)
    fireEvent.change(cpu, { target: { value: '5' } })
    state.api.adminUpdateUser.mockRejectedValue(
      new ApiError({ status: 0, code: 'NETWORK', message: 'lost', uncertainWrite: true }),
    )
    for (const attempt of [1, 2, 3]) {
      if (attempt === 3) fireEvent.change(cpu, { target: { value: '6' } })
      fireEvent.click(save)
      await waitFor(() => expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(attempt))
      await waitFor(() => expect(save).not.toBeDisabled())
    }
    const [first, second, third] = state.api.adminUpdateUser.mock.calls
    expect(first[2]).toBeTruthy()
    expect(second[2]).toBe(first[2])
    expect(third[2]).not.toBe(first[2])
  })
  it('冲突后重新读取到相同版本，允许继续编辑，无需重填或自动提交', async () => {
    const view = await editor()
    const cpu = view.getByLabelText(/CPU 上限/)
    fireEvent.change(cpu, { target: { value: '4.5' } })
    const save = view.getByRole('button', { name: '保存额度' })
    state.api.adminUpdateUser.mockRejectedValueOnce(
      new ApiError({ status: 409, code: 'CONFLICT', message: 'stale', details: { reason: 'settings_changed' } }),
    )
    state.api.adminGetUser.mockResolvedValue({ ...member })
    fireEvent.click(save)
    await waitFor(() => expect(state.api.adminGetUser.mock.calls.length).toBeGreaterThan(1))
    await waitFor(() => expect(save).toBeEnabled())
    expect(cpu).toHaveValue(4.5)
    expect(view.getByLabelText(/变更原因/)).toHaveValue('测试修改')
    expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1)
    expect(await view.findByText(/上次修改没有保存/)).toBeVisible()
  })
  it('编辑途中后端回滚到旧版，重新读取后保留输入并暂停编辑', async () => {
    const view = await editor()
    const cpu = view.getByLabelText(/CPU 上限/)
    fireEvent.change(cpu, { target: { value: '5' } })
    state.api.adminUpdateUser.mockRejectedValueOnce(
      new ApiError({ status: 404, code: 'NOT_FOUND', message: 'old server' }),
    )
    state.api.adminGetUser.mockResolvedValue({ ...member, settings_revision: undefined })
    const save = view.getByRole('button', { name: '保存额度' })
    fireEvent.click(save)
    expect(await view.findByText('需要重新读取成员设置')).toBeVisible()
    expect(save).toBeDisabled()
    expect(cpu).toHaveValue(5)
    expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1)
  })
  it.each([
    ['home_migration_in_progress', '个人盘正在迁移，请在迁移完成后再调整容量。'],
    ['home_adjustment_in_progress', '上一次磁盘调整还在进行，请稍后重试。'],
    ['active_compute', '请先停止工作区，等排队或运行中的训练结束后再试。'],
  ])('调整被阻止时保留容量并说明原因 %s', async (reason, message) => {
    const view = await editor()
    const disk = view.getByLabelText(/个人磁盘容量/)
    fireEvent.change(disk, { target: { value: '150' } })
    state.api.adminUpdateUser.mockRejectedValueOnce(
      new ApiError({ status: 409, code: 'CONFLICT', message: 'cannot resize', details: { reason } }),
    )
    fireEvent.click(view.getByRole('button', { name: '保存额度' }))
    expect(await view.findByText(message)).toBeVisible()
    expect(disk).toHaveValue(150)
    expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1)
  })
  it('保存提示紧邻提交按钮，刷新读到不同的设置后不再宣称当前值是本次保存的结果', async () => {
    const view = await editor()
    const save = view.getByRole('button', { name: '保存额度' })
    const row = save.closest('.member-save')!
    fireEvent.change(view.getByLabelText(/CPU 上限/), { target: { value: '12.5' } })
    state.api.adminGetUser.mockResolvedValue(normalized)
    state.api.adminUpdateUser.mockResolvedValue(normalized)
    fireEvent.click(save)
    expect(row).toContainElement(await view.findByText('已保存'))
    await waitFor(() => expect(state.api.adminGetUser.mock.calls.length).toBeGreaterThanOrEqual(2))
    state.api.adminGetUser.mockResolvedValue(member)
    fireEvent.click(view.getByRole('button', { name: '刷新成员' }))
    expect(row).toContainElement(await view.findByText('保存后设置已变化'))
    expect(view.queryByText('已保存')).toBeNull()
    expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1)
    fireEvent.change(view.getByLabelText(/变更原因/), { target: { value: '新修改' } })
    expect(view.queryByText('保存后设置已变化')).toBeNull()
  })

  it('单独调整 CPU 时，不把另一笔扩容结果作为本次保存提示', async () => {
    const view = await editor()
    const saved = { ...normalized, home: { ...member.home, status: 'PROVISIONING' } }
    state.api.adminGetUser.mockResolvedValue(saved)
    state.api.adminUpdateUser.mockResolvedValue(saved)
    fireEvent.change(view.getByLabelText(/CPU 上限/), { target: { value: '12.5' } })
    fireEvent.click(view.getByRole('button', { name: '保存额度' }))
    await waitFor(() => expect(view.container.querySelector('.member-save')).toHaveTextContent('已保存'))
    expect(state.api.adminUpdateUser.mock.calls[0][1].limits).toEqual({ cpu_millicores: 12500 })
  })

  it('仅在本次调整的磁盘收到对应容量的回执后显示生效', async () => {
    const view = await editor()
    const target = 150 * 2 ** 30
    const saved = {
      ...member,
      settings_revision: 'resizing',
      limits: { ...member.limits, home_bytes: target },
      home: { ...member.home, status: 'PROVISIONING' },
    }
    state.api.adminGetUser.mockResolvedValue(saved)
    state.api.adminUpdateUser.mockResolvedValue(saved)
    fireEvent.change(view.getByLabelText(/个人磁盘容量/), { target: { value: '150' } })
    const save = view.getByRole('button', { name: '保存额度' })
    const row = save.closest('.member-save')!
    fireEvent.click(save)
    await waitFor(() => expect(row).toHaveTextContent('个人磁盘调整中'))
    const reload = view.getByRole('button', { name: '刷新成员' })
    for (const size of [target / 2, target]) {
      const home = {
        ...member.home,
        status: 'READY',
        quota: { ...member.home.quota, configured: true, hard_limit_bytes: size },
      }
      state.api.adminGetUser.mockResolvedValue({ ...saved, home })
      await waitFor(() => expect(reload).toBeEnabled())
      const gets = state.api.adminGetUser.mock.calls.length
      fireEvent.click(reload)
      await waitFor(() => expect(state.api.adminGetUser.mock.calls.length).toBeGreaterThan(gets))
      await waitFor(() => expect(reload).toBeEnabled())
      expect(row).toHaveTextContent(size === target ? '个人磁盘已生效' : '个人磁盘调整中')
    }
    expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1)
  })

  it('个人盘开通后保留正在编辑的草稿', async () => {
    const view = await editor()
    const cpu = view.getByLabelText(/CPU 上限/)
    fireEvent.change(cpu, { target: { value: '15' } })
    const ready = { ...member, home: { ...member.home, status: 'READY' } }
    state.api.adminGetUser.mockResolvedValue(ready)
    fireEvent.click(view.getByRole('button', { name: '刷新成员' }))
    await waitFor(() => expect(state.api.adminGetUser).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(view.getByLabelText(/CPU 上限/)).toHaveValue(15))
    expect(view.getByLabelText(/变更原因/)).toHaveValue('测试修改')
    expect(view.queryByText('成员设置已更新')).toBeNull()
  })
})
