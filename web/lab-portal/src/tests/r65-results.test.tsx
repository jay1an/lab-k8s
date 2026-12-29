import { MemoryRouter } from './MemoryRouter'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Move, Snapshot } from '../api/coderWorkspaces'
import type { WorkspaceImage } from '../api/environments'
import { TrainingOutput } from '../components/TrainingOutput'
import base from '../fixtures/me/me-basic.json'
import sample from '../fixtures/resources/workspaces-own-synthetic.json'
import connections from '../fixtures/resources/connections-synthetic.json'

const stub = vi.hoisted(() => ({ savedPlan: vi.fn(), change: vi.fn(), list: vi.fn() }))
vi.mock('../api/coderWorkspaces', async original => ({
  ...await original<typeof import('../api/coderWorkspaces')>(), savedPlan: stub.savedPlan, changeWorkspace: stub.change,
}))
vi.mock('../hooks/useWorkspaceList', () => ({ useWorkspaceList: stub.list }))
const storage = { exchange_bytes: 0 }
vi.mock('../portal/StorageAccess', () => ({ useStorageAccess: () => ({ access: storage }) }))
const api = { listWorkspaceImages: vi.fn(), getWorkspaceConnections: vi.fn() }
const me = structuredClone(base)
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => ({ api, me, env: { mode: 'fixture' } }) }))

const id = 'da63654f-2d70-4625-9b74-9d4d379718fb'
const data = { ...sample.items[0], status: 'stopped', agent_status: 'disconnected' }
const snapshot: Snapshot = {
  owner: data.owner_id, id: data.id, name: data.name, template: 'tpl', slug: 'lab-cpu-small',
  status: 'stopped', build: 'build', version: 'v2', activeVersion: 'v2', lastUsed: 0,
  outdated: false, needsUpdate: false, canChange: true,
}
const image: WorkspaceImage = { template_slug: snapshot.slug, template_version_id: 'v2', pool: 'cpu',
  label: 'CPU 通用', environment: 'notebook', jupyter: true, default: true, gpu_type_ids: [], max_gpu_cards: 0 }
const plan = { cpu: '1', memory: '2', count: 0, host: 'auto', typeId: '', personalId: '', environment: 'notebook' }
const item = { row: data, snapshot }
const changed = vi.fn()
const view = (finished = true) => <MemoryRouter><TrainingOutput id={id} finished={finished} /></MemoryRouter>
const see = () => screen.getByRole('button', { name: '用 CPU 查看' })
const start = () => screen.getByRole('button', { name: '启动工作区' })

beforeEach(() => {
  storage.exchange_bytes = 0
  changed.mockClear()
  stub.list.mockReset().mockReturnValue({ items: [item], changed })
  stub.savedPlan.mockReset().mockResolvedValue(plan)
  stub.change.mockReset()
  api.listWorkspaceImages.mockReset().mockResolvedValue({ items: [image] })
  api.getWorkspaceConnections.mockReset().mockResolvedValue(connections)
})
afterEach(cleanup)

describe('结果页和个人工作区', () => {
  it('已完成的本人任务直接打开对应网盘目录，未开通、进行中或编号错误时不显示', () => {
    const { rerender } = render(view())
    const link = () => screen.queryByRole('link', { name: '在网盘查看结果' })
    expect(link()).toBeNull()
    storage.exchange_bytes = 10 * 1024 ** 3
    rerender(view(false))
    expect(link()).toBeNull()
    expect(screen.queryByText('查看占用与整理副本')).toBeNull()
    rerender(view())
    const target = new URL(link()!.getAttribute('href')!)
    expect(target.origin + target.pathname).toBe('https://cloud.lab.apple1ab.site/apps/user_oidc/login/1')
    const files = new URL(target.searchParams.get('redirectUrl')!, target.origin)
    expect(files.origin).toBe(target.origin)
    expect(files.pathname).toBe('/apps/files/files')
    expect(files.searchParams.get('dir')).toBe('/训练结果/' + id)
    expect(stub.change).not.toHaveBeenCalled()
    rerender(<MemoryRouter><TrainingOutput id={'../' + id} finished /></MemoryRouter>)
    expect(link()).toBeNull()
    expect(screen.queryByText('查看占用与整理副本')).toBeNull()
  })
  it('仅在训练结束且已有本人的可用 CPU 工作区时提供启动入口', () => {
    const page = render(view(false))
    const none = () => expect(screen.queryByText('用 CPU 查看')).toBeNull()
    none()
    for (const entry of [
      { ...item, snapshot: undefined },
      { ...item, row: { ...data, owner_id: 'other' } },
      { ...item, snapshot: { ...snapshot, slug: 'lab-gpu-t4' } },
      { ...item, snapshot: { ...snapshot, personal: true, needsUpdate: true } },
      { ...item, snapshot: { ...snapshot, canChange: false } },
    ]) {
      stub.list.mockReturnValue({ items: [entry] })
      page.rerender(view())
      none()
    }
    stub.list.mockReturnValue({ items: [item], error: Error('offline') })
    page.rerender(view())
    none()
    expect(stub.change).not.toHaveBeenCalled()
    expect(stub.savedPlan).not.toHaveBeenCalled()
  })
  it('先确认资源，可取消。只启动一次，等本次启动就绪才能看到结果', async () => {
    const page = render(view())
    fireEvent.click(see())
    expect(await screen.findByText(/CPU 通用 · 1 核 · 2 GiB/)).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: '取消' }))
    expect(stub.change).not.toHaveBeenCalled()
    fireEvent.click(see())
    await screen.findByText(/CPU 通用/)
    let resolve!: (value: Partial<Move>) => void
    stub.change.mockImplementationOnce(() => new Promise(r => { resolve = r }))
    fireEvent.click(start())
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(stub.change).toHaveBeenCalledWith(api, snapshot.owner, snapshot, 'start', expect.anything(), plan)
    expect(stub.change).toHaveBeenCalledTimes(1)
    await act(async () => resolve({ id: data.id, build: 'fresh', name: data.name }))
    expect(changed).toHaveBeenCalledWith(data.id)
    expect(screen.getByText(/正在启动/)).toBeVisible()
    const ready = (build: string) => ({ row: sample.items[0], snapshot: { ...snapshot, status: 'running', build } })
    stub.list.mockReturnValue({ items: [ready('old')] })
    page.rerender(view())
    expect(api.getWorkspaceConnections).not.toHaveBeenCalled()
    let connect!: (value: typeof connections) => void
    api.getWorkspaceConnections.mockImplementationOnce(() => new Promise(r => { connect = r }))
    stub.list.mockReturnValue({ items: [ready('fresh')] })
    page.rerender(view())
    expect(screen.getByRole('link', { name: '正在启动 JupyterLab' })).toHaveAttribute('href', '/workspaces?selected=' + data.id)
    await act(async () => connect(connections))
    expect(await screen.findByRole('link', { name: '在 JupyterLab 打开' })).toHaveAttribute('href',
      connections.items[1].href+'lab/tree/LabRuns/'+id+'/project')
    fireEvent.click(screen.getByText('查看占用与整理副本'))
    expect(await screen.findByRole('link', { name: '打开本次任务目录' })).toHaveAttribute('href',
      connections.items[1].href+'lab/tree/LabRuns/'+id+'/')
    expect(screen.getByRole('button', { name: '复制查看命令' })).toBeVisible()
    expect(stub.change).toHaveBeenCalledTimes(1)
  })
  it('服务端缺少 CPU 镜像的硬件信息时，不能直接启动', async () => {
    api.listWorkspaceImages.mockResolvedValue({ items: [{ ...image, max_gpu_cards: undefined }] })
    render(view())
    fireEvent.click(see())
    await screen.findByText(/没有可用的 JupyterLab/)
    expect(screen.queryByRole('button', { name: '启动工作区' })).not.toBeInTheDocument()
    expect(stub.change).not.toHaveBeenCalled()
  })
  it('换选工作区时重新核对环境，版本更新需要明确操作', async () => {
    const second = { ...snapshot, id: 'next', build: 'other', name: 'cpu-next', outdated: true, version: 'v1' }
    stub.list.mockReturnValue({ items: [item, { row: { ...data, id: 'next', name: 'cpu-next' }, snapshot: second }] })
    stub.savedPlan.mockResolvedValueOnce({ ...plan, environment: 'editor' })
    render(view())
    fireEvent.click(see())
    await screen.findByText(/没有可用的 JupyterLab/)
    fireEvent.change(screen.getByLabelText('CPU 工作区'), { target: { value: 'other' } })
    expect(await screen.findByText(/最新模板/)).toBeVisible()
    expect(stub.change).not.toHaveBeenCalled()
    stub.change.mockRejectedValueOnce(Error('network'))
    fireEvent.click(screen.getByRole('button', { name: '更新并启动' }))
    expect(stub.change).toHaveBeenCalledWith(api, snapshot.owner, second, 'update', expect.anything(), plan)
    await screen.findByRole('alert')
    expect(within(screen.getByRole('dialog')).queryByText('更新并启动')).toBeNull()
    expect(changed).not.toHaveBeenCalled()
  })
  it('刷新后不能把旧确认切到另一个同名实例', async () => {
    const page = render(view())
    fireEvent.click(see())
    await waitFor(() => expect(start()).toBeEnabled())
    stub.list.mockReturnValue({ items: [{ ...item, snapshot: { ...snapshot, build: 'new' } }] })
    await act(async () => page.rerender(view()))
    expect(screen.getByText(/状态已变化/)).toBeVisible()
    expect(screen.queryByText('启动工作区')).toBeNull()
    expect(stub.change).not.toHaveBeenCalled()
  })
})
