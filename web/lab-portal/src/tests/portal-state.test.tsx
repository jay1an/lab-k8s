import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { PortalApi } from '../api/client'
import { ApiError } from '../api/client'
import { resourceSnapshot } from '../api/resources-fixtures'
import rawWorkspaces from '../fixtures/resources/workspaces-own-synthetic.json'
import rawConnections from '../fixtures/resources/connections-synthetic.json'
import { ResourcesPage } from '../pages/ResourcesPage'
import { WorkspacesPage } from '../pages/WorkspacesPage'

const holder = vi.hoisted(() => ({ value: null as unknown }))
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => holder.value }))
const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T

function context(api: Partial<PortalApi>) {
  holder.value = { api, me: { subject: { status: 'active', coder_user_id: '11111111-1111-4111-8111-111111111111' } } }
}

beforeEach(() => {
  cleanup()
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('过期、会话与连接状态', () => {
  it('来源过期并刷新失败后不继续显示最新', async () => {
    let clock = Date.now()
    vi.spyOn(Date, 'now').mockImplementation(() => clock)
    const getResourceSnapshot = vi
      .fn()
      .mockResolvedValueOnce(resourceSnapshot('fresh', clock))
      .mockRejectedValue(new Error('synthetic source unavailable'))
    context({ getResourceSnapshot })
    render(<ResourcesPage />)
    await screen.findByText('计算节点汇总')
    expect(screen.getAllByText('最新').length).toBeGreaterThan(0)

    clock += 180_000
    fireEvent.click(screen.getByRole('button', { name: '刷新' }))
    await screen.findByText('更新失败，显示上次获取的数据')
    expect(screen.queryAllByText('最新')).toHaveLength(0)
    // 过期后当前值按契约显示未知，不继续展示旧分配数
    expect(screen.getAllByText('未知').length).toBeGreaterThan(0)
  })

  it('工作区列表有下一页时提供继续读取入口', async () => {
    const listMyWorkspaces = vi.fn().mockResolvedValue({ ...clone(rawWorkspaces), next_cursor: 'next-own-page' })
    context({ listMyWorkspaces })
    render(<MemoryRouter><WorkspacesPage /></MemoryRouter>)
    await screen.findByText('demo-training')
    expect(screen.queryByRole('button', { name: /更多|下一页|下一批/ })).not.toBeNull()
  })

  it('连接失败后的重试会重新请求而不是收起卡片', async () => {
    const getWorkspaceConnections = vi
      .fn()
      .mockRejectedValueOnce(new Error('synthetic first failure'))
      .mockResolvedValue(clone(rawConnections))
    context({ listMyWorkspaces: vi.fn().mockResolvedValue(clone(rawWorkspaces)), getWorkspaceConnections })
    render(<MemoryRouter><WorkspacesPage /></MemoryRouter>)
    await screen.findByText('demo-training')
    fireEvent.click(screen.getByRole('button', { name: '查看连接方式' }))
    fireEvent.click(await screen.findByRole('button', { name: '重试' }))
    await waitFor(() => expect(getWorkspaceConnections).toHaveBeenCalledTimes(2))
  })

  it('工作区列表刷新收到 401 后清除旧工作区', async () => {
    const listMyWorkspaces = vi
      .fn()
      .mockResolvedValueOnce(clone(rawWorkspaces))
      .mockRejectedValue(new ApiError({ status: 401, code: 'UNAUTHENTICATED', message: 'synthetic expired session' }))
    context({ listMyWorkspaces })
    render(<MemoryRouter><WorkspacesPage /></MemoryRouter>)
    await screen.findByText('demo-training')
    fireEvent.click(screen.getByRole('button', { name: /刷新/ }))
    await waitFor(() => expect(listMyWorkspaces).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(screen.queryByText('demo-training')).not.toBeInTheDocument())
  })

  it('刷新确认已停止后不保留旧的可用连接', async () => {
    const stopped = clone(rawWorkspaces)
    stopped.items[0].status = 'stopped'
    stopped.items[0].agent_status = 'disconnected'
    const listMyWorkspaces = vi.fn().mockResolvedValueOnce(clone(rawWorkspaces)).mockResolvedValue(stopped)
    context({ listMyWorkspaces, getWorkspaceConnections: vi.fn().mockResolvedValue(clone(rawConnections)) })
    render(<MemoryRouter><WorkspacesPage /></MemoryRouter>)
    await screen.findByText('demo-training')
    fireEvent.click(screen.getByRole('button', { name: '查看连接方式' }))
    await screen.findByText('网页终端')
    expect(screen.queryAllByRole('link', { name: '打开' }).length).toBeGreaterThan(0)

    fireEvent.click(screen.getByRole('button', { name: /刷新/ }))
    await waitFor(() => expect(listMyWorkspaces).toHaveBeenCalledTimes(2))
    await waitFor(() =>
      expect(screen.getByText('demo-training').closest('.workspace-card')?.querySelector('.workspace-badges')?.textContent).toContain(
        '已停止',
      ),
    )
    expect(screen.queryAllByRole('link', { name: '打开' })).toHaveLength(0)
  })

  it('连接成功后可用“重新读取”重新核验', async () => {
    const getWorkspaceConnections = vi.fn().mockResolvedValue(clone(rawConnections))
    context({ listMyWorkspaces: vi.fn().mockResolvedValue(clone(rawWorkspaces)), getWorkspaceConnections })
    render(<MemoryRouter><WorkspacesPage /></MemoryRouter>)
    await screen.findByText('demo-training')
    fireEvent.click(screen.getByRole('button', { name: '查看连接方式' }))
    await screen.findByText('网页终端')
    fireEvent.click(screen.getByRole('button', { name: '重新读取' }))
    await waitFor(() => expect(getWorkspaceConnections).toHaveBeenCalledTimes(2))
  })
})
