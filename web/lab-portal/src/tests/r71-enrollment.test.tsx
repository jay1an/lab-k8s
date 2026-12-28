import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { StudentSetupPanel } from '../pages/admin/StudentSetupPanel'
import { studentSetup } from '../api/studentSetup'
import { memberPatch, memberSettings } from '../lib/memberBudget'
import type { AdminUser } from '../api/types'
import observed from '../fixtures/r13-observed-state.json'

const api = vi.hoisted(() => ({ adminStudentSetup: vi.fn(), adminEnrollStudent: vi.fn() }))
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => ({ api }) }))

const profiles = [
  { key: 'starter', cores: 2, memory_gib: 8, home_gib: 20, workspaces: 1 },
  { key: 'research', cores: 4, memory_gib: 16, home_gib: 50, workspaces: 2 },
]
const available = studentSetup({ stage: 'available', options: profiles })
const member = observed.admin_users.find(u => u.subject.username === 'r8-member') as AdminUser
const fresh: AdminUser = { ...member, home: { ...member.home, status: 'NOT_CONFIGURED' } }
const panel = () => render(<StudentSetupPanel user={fresh} unavailable={false} />)

beforeEach(() => {
  api.adminStudentSetup.mockReset().mockResolvedValue(available)
  api.adminEnrollStudent.mockReset()
})
afterEach(cleanup)

describe('开通开发环境', () => {
  it('显示服务端给出的配置，在管理员确认后才开通，重复点击只发送一次', async () => {
    api.adminEnrollStudent.mockResolvedValue({ stage: 'namespace', profile: 'research' })
    panel()
    const option = await screen.findByRole('radio', { name: /日常科研.*16 GiB.*50 GiB/ })
    fireEvent.click(option)
    fireEvent.click(screen.getByRole('button', { name: '开通开发环境' }))
    expect(api.adminEnrollStudent).not.toHaveBeenCalled()
    expect(screen.getByRole('dialog')).toHaveTextContent('@' + member.subject.username)
    fireEvent.click(screen.getByText('取消'))
    expect(api.adminEnrollStudent).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '开通开发环境' }))
    const accept = screen.getByRole('button', { name: /确认开通/ })
    fireEvent.click(accept)
    fireEvent.click(accept)
    expect(api.adminEnrollStudent).toHaveBeenCalledTimes(1)
    expect(api.adminEnrollStudent).toHaveBeenCalledWith(fresh.subject.coder_user_id, fresh.subject.username, 'research', expect.any(String))
    expect(await screen.findByText(/日常科研 · 正在开通/)).toBeVisible()
    expect(screen.getByText('配置工作区')).toHaveAttribute('aria-current', 'step')
    expect(screen.queryByRole('button', { name: /开通/ })).not.toBeInTheDocument()
  })

  it('跳过已有自定义配置的账号，缺少配置时不显示开通操作', async () => {
    api.adminStudentSetup.mockResolvedValue({ stage: 'blocked', reason: 'existing_setup' })
    panel()
    expect(await screen.findByText(/已有单独配置/)).toBeVisible()
    expect(screen.queryByRole('button', { name: /开通/ })).toBeNull()
    for (const options of [[], profiles.concat(profiles), [{ ...profiles[0], cores: 0 }], [{ ...profiles[0], key: 'gpu' }]]) {
      expect(() => studentSetup({ stage: 'available', options })).toThrow()
    }
  })

  it('网络中断时重新核对进度，不把重试变成重复开通', async () => {
    api.adminEnrollStudent.mockRejectedValue(new Error('timeout'))
    api.adminStudentSetup.mockResolvedValueOnce(available).mockResolvedValue({ stage: 'storage', profile: 'starter' })
    panel()
    fireEvent.click(await screen.findByRole('button', { name: '开通开发环境' }))
    fireEvent.click(screen.getByRole('button', { name: /确认开通/ }))
    await waitFor(() => expect(screen.getByText('准备个人盘')).toHaveAttribute('aria-current', 'step'))
    expect(api.adminEnrollStudent).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('button', { name: /开通/ })).toBeNull()
  })

  it('禁止调低已申请的 Longhorn 目标', () => {
    const home = { ...fresh.home, status: 'PROVISIONING' as const, backend: { kind: 'longhorn' as const },
      quota: { ...fresh.home.quota, hard_limit_bytes: 10 * 2 ** 30, used_bytes: 0, requested_bytes: 20 * 2 ** 30 } }
    const user = { ...fresh, settings_revision:'current', home, limits: { ...fresh.limits, home_bytes: 20 * 2 ** 30 } }
    const draft = memberSettings(user)
    draft.limits.home_bytes = '15'
    expect(() => memberPatch(user, draft, '调整容量')).toThrow(/只能扩容/)
  })
})
