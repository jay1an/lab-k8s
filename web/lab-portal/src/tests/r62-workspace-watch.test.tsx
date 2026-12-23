import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { watchWorkspaceChange } from '../api/coderWorkspaces'
import { useWorkspaceList } from '../hooks/useWorkspaceList'

const id = (n: number) => 'aaaaaaaa-a111-4000-abab-' + String(n).padStart(12, '0')
const owner = id(2)
const row = { id: id(3), owner_id: owner, status: 'starting', agent_status: 'connecting', name: 'work' }
const list = vi.fn()
const api = { mode: 'live' as const, listMyWorkspaces: list }
const context = { api, me: { subject: { coder_user_id: owner } } }
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => context }))
vi.mock('../api/coderWorkspaces', async load => ({
  ...await load<typeof import('../api/coderWorkspaces')>(),
  listSnapshots: async () => new Map([[row.id, { id: row.id, build: id(10), name: row.name, owner, status: row.status }]]),
}))

class FakeWatch {
  static instances: FakeWatch[] = []
  url: string
  close = vi.fn()
  onerror: (() => void) | null = null
  onmessage: ((m: { data: string }) => void) | null = null
  constructor(url: string) {
    this.url = url
    FakeWatch.instances.push(this)
  }
  event(status = 'running', overrides: Record<string, unknown> = {}) {
    this.onmessage?.({ data: JSON.stringify({ type: 'data', data: {
      id: row.id, owner_id: owner, latest_build: { id: id(10), status, workspace_id: row.id, workspace_owner_id: owner },
      ...overrides,
    } }) })
  }
}

let visibility: DocumentVisibilityState = 'visible'
beforeEach(() => {
  vi.useFakeTimers()
  FakeWatch.instances.length = 0
  vi.stubGlobal('location', new URL('https://coder.example.invalid/lab/'))
  vi.stubGlobal('WebSocket', FakeWatch)
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility)
  visibility = 'visible'
  list.mockReset().mockResolvedValue({ items: [row] })
  context.me.subject.coder_user_id = owner
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})
const tick = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })

describe('工作区状态通知', () => {
  it('只观察正式同站点本人工作区，过滤错配、重复与无效消息', async () => {
    const changed = vi.fn()
    expect(watchWorkspaceChange({ mode: 'fixture' }, owner, row.id, changed)).toBeUndefined()
    expect(watchWorkspaceChange(api, owner, 'not/an/id', changed)).toBeUndefined()
    const stop = watchWorkspaceChange(api, owner, row.id, changed)
    const [watch] = FakeWatch.instances
    expect(watch.url).toBe('wss://coder.example.invalid/api/v2/workspaces/' + row.id + '/watch-ws')
    watch.event('running', { owner_id: id(9) })
    watch.event('running', { id: id(9) })
    watch.event('running', { latest_build: { workspace_owner_id: id(9) } })
    watch.onmessage?.({ data: 'invalid' })
    watch.onmessage?.({ data: '{"type":"ping"}' })
    await tick(120)
    expect(changed).not.toHaveBeenCalled()
    watch.event()
    watch.event()
    await tick(110)
    expect(changed).toHaveBeenCalledTimes(1)
    watch.event()
    await tick(1000)
    expect(changed).toHaveBeenCalledTimes(1)
    watch.event('stopping')
    stop?.()
    await tick(1000)
    expect(changed).toHaveBeenCalledTimes(1)
    expect(watch.close).toHaveBeenCalledTimes(1)
  })

  it('必须重新读取授权列表，通知不直接改变界面或提供链接', async () => {
    const hook = renderHook(() => useWorkspaceList(row.id, true))
    await tick()
    const [watch] = FakeWatch.instances
    watch.event('running', { href: 'https://example.invalid' })
    await tick(120)
    expect(list).toHaveBeenCalledTimes(2)
    expect(hook.result.current.items[0].row).toEqual(row)
    list.mockResolvedValue({ items: [] })
    watch.event('deleted')
    await tick(900)
    expect(hook.result.current.items).toEqual([])
    expect(watch.close).toHaveBeenCalledTimes(1)
    hook.unmount()
  })

  it('隐藏页面或切换账号后立即关闭，迟到事件不再刷新', async () => {
    const hook = renderHook(() => useWorkspaceList(row.id, true))
    await tick()
    const [first] = FakeWatch.instances
    first.event()
    visibility = 'hidden'
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    await tick(150)
    expect(first.close).toHaveBeenCalledTimes(1)
    expect(list).toHaveBeenCalledTimes(1)
    visibility = 'visible'
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    await tick()
    const second = FakeWatch.instances[1]
    context.me.subject.coder_user_id = id(5)
    hook.rerender()
    await tick()
    expect(second.close).toHaveBeenCalledTimes(1)
    expect(hook.result.current.items).toEqual([])
    hook.unmount()
  })

  it('通知中断时仍能通过定期查询恢复，未知链接不触发订阅', async () => {
    const hook = renderHook(() => useWorkspaceList(id(99), true))
    await tick()
    expect(FakeWatch.instances).toHaveLength(0)
    act(() => hook.result.current.changed(row.id))
    await tick()
    const [watch] = FakeWatch.instances
    watch.onerror?.()
    const before = list.mock.calls.length
    await tick(2600)
    expect(list.mock.calls.length).toBeGreaterThan(before)
    expect(FakeWatch.instances).toHaveLength(1)
    hook.unmount()
  })
})
