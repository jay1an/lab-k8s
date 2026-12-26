import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { WorkspaceShortcuts } from '../components/WorkspaceShortcuts'
import { CopyButton } from '../components/CopyButton'
import rawConnections from '../fixtures/resources/connections-synthetic.json'
import sample from '../fixtures/resources/workspaces-own-synthetic.json'
import type { WorkspaceSummary } from '../api/resources-types'
import { refreshPortalData } from '../lib/refresh'

const row = sample.items[0] as WorkspaceSummary
const subject = { status: 'active', coder_user_id: row.owner_id }
const api = { getWorkspaceConnections: vi.fn() }
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => ({ me: { subject }, api }) }))

beforeEach(() => {
  subject.status = 'active'
  subject.coder_user_id = row.owner_id
  api.getWorkspaceConnections.mockReset().mockResolvedValue(rawConnections)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const links = (ws = row) => <MemoryRouter><WorkspaceShortcuts row={ws} to="/workspaces" /></MemoryRouter>

describe('首页快捷连接', () => {
  it('只展示已就绪应用，账号变化立即清空', async () => {
    const view = render(links())
    expect(await screen.findByRole('link', { name: '网页终端' })).toHaveAttribute('href', rawConnections.items[0].href)
    expect(screen.getByRole('link', { name: 'JupyterLab' })).toHaveAttribute('target', '_blank')
    expect(screen.queryByText('VS Code')).toBeNull()
    expect(screen.getByText('复制 SSH 命令')).toBeVisible()
    subject.coder_user_id = 'other-owner'
    await act(async () => view.rerender(links()))
    expect(screen.queryByText('网页终端')).toBeNull()
    expect(screen.queryByText('复制 SSH 命令')).toBeNull()
    expect(api.getWorkspaceConnections).toHaveBeenCalledTimes(1)
  })
  it('停用、未就绪、已停止的工作区不请求连接', async () => {
    const view = render(links({ ...row, status: 'stopped' }))
    view.rerender(links({ ...row, agent_status: 'disconnected' }))
    subject.status = 'suspended'
    await act(async () => view.rerender(links()))
    expect(api.getWorkspaceConnections).not.toHaveBeenCalled()
  })
  it('旧状态和不匹配的结果不恢复链接，用户可以重试', async () => {
    api.getWorkspaceConnections.mockResolvedValueOnce({ ...rawConnections, workspace_id: 'other' })
      .mockResolvedValueOnce({ ...rawConnections, workspace_status: 'stopped' })
    render(links())
    fireEvent.click(await screen.findByText('重新获取连接'))
    fireEvent.click(await screen.findByText('重新获取连接'))
    await screen.findByText('网页终端')
    api.getWorkspaceConnections.mockRejectedValueOnce(new Error('offline'))
    act(refreshPortalData)
    await screen.findByText('重新获取连接')
    expect(screen.queryByText('网页终端')).toBeNull()
    expect(screen.queryByText('复制 SSH 命令')).toBeNull()
  })
  it('后台过期后重新查询，旧连接在等待期间隐藏', async () => {
    let time = Date.now()
    vi.spyOn(Date, 'now').mockImplementation(() => time)
    render(links())
    await screen.findByText('网页终端')
    api.getWorkspaceConnections.mockResolvedValueOnce({ ...rawConnections, items: [] })
    time += 65_000
    fireEvent(document, new Event('visibilitychange'))
    expect(screen.queryByText('网页终端')).toBeNull()
    await screen.findByText('查看连接方式')
    expect(api.getWorkspaceConnections).toHaveBeenCalledTimes(2)
  })
  it('终端可用时等待应用就绪，重查保留当前有效连接', async () => {
    let time = Date.now()
    vi.spyOn(Date, 'now').mockImplementation(() => time)
    const data = structuredClone(rawConnections)
    Object.assign(data.items[1], { status: 'starting', reason_code: 'app_starting', href: null, access_mode: 'none' })
    let finish!: () => void
    api.getWorkspaceConnections.mockResolvedValueOnce(data).mockImplementationOnce(
      () => new Promise(resolve => { finish = () => resolve(rawConnections) }))
    render(links())
    await screen.findByText('网页终端')
    expect(screen.queryByText('JupyterLab')).toBeNull()
    time += 5000
    fireEvent(document, new Event('visibilitychange'))
    expect(api.getWorkspaceConnections).toHaveBeenCalledTimes(2)
    expect(screen.getByText('网页终端')).toBeVisible()
    await act(async () => { finish() })
    expect(screen.getByText('JupyterLab')).toBeVisible()
  })
})

describe('复制内容', () => {
  it('只有写入成功时提示已复制', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    render(<CopyButton value="first" label="复制" copiedLabel="完成" />)
    fireEvent.click(screen.getByText('复制'))
    await screen.findByText('完成')
    expect(writeText).toHaveBeenCalledWith('first')
    expect(screen.queryByRole('textbox')).toBeNull()
  })
  it('剪贴板不可用时选中完整内容，Escape 返回按钮', async () => {
    vi.stubGlobal('navigator', {})
    render(<CopyButton value={'one\ntwo'} label="复制" copiedLabel="完成" />)
    const button = screen.getByText('复制')
    fireEvent.click(button)
    const box = (await screen.findByRole('textbox')) as HTMLTextAreaElement
    expect(box).toHaveFocus()
    expect(box.selectionStart).toBe(0)
    expect(box.selectionEnd).toBe(7)
    expect(screen.queryByText('完成')).toBeNull()
    fireEvent.keyDown(box, { key: 'Escape' })
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(button).toHaveFocus()
  })
  it('值切换后忽略旧写入回执', async () => {
    let done!: () => void
    const writeText = () => new Promise<void>(resolve => { done = resolve })
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    const widget = (value: string) => <CopyButton value={value} label="复制" copiedLabel="完成" />
    const view = render(widget('a'))
    fireEvent.click(screen.getByText('复制'))
    view.rerender(widget('b'))
    await act(async () => { done() })
    expect(screen.queryByText('完成')).toBeNull()
    expect(screen.queryByRole('textbox')).toBeNull()
  })
})
