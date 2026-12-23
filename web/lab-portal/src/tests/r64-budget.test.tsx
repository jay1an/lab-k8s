import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useWorkspaceReleases } from '../hooks/useWorkspaceReleases'
import type { PortalApi } from '../api/client'
import type { Me } from '../api/types'

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks() })

const session = (used: number, held = 0, owner = 'member') => ({
  subject: { coder_user_id: owner }, usage: { usage: { workspaces: used }, reserved: { workspaces: held } },
}) as unknown as Me

function setup(n = 1) {
  const api = { getMyUsage: vi.fn().mockResolvedValue(session(n).usage) }
  const refresh = vi.fn()
  const view = renderHook(me => useWorkspaceReleases(api as unknown as PortalApi, me, refresh), { initialProps: session(n) })
  return { ...view, api, refresh }
}

describe('工作区停机后的额度确认', () => {
  it('没有确认前不减少占用，计入预留并在数据更新后停止查询', async () => {
    const { result, rerender, api, refresh } = setup()
    act(() => result.current.noteStop('ws'))
    api.getMyUsage.mockResolvedValueOnce(session(0, 1).usage).mockResolvedValue(session(0).usage)
    await act(() => vi.advanceTimersByTimeAsync(2500))
    expect(refresh).not.toHaveBeenCalled()
    expect(result.current.releasing).toEqual(['ws'])
    await act(() => vi.advanceTimersByTimeAsync(2500))
    expect(refresh).toHaveBeenCalledTimes(1)
    rerender(session(0))
    expect(result.current.releasing).toBeUndefined()
    await act(() => vi.advanceTimersByTimeAsync(60000))
    expect(api.getMyUsage).toHaveBeenCalledTimes(2)
  })
  it('多个停机请求只跟踪一次，旧账号的回执不作用于新账号', async () => {
    const { result, rerender, api, refresh } = setup(3)
    act(() => {
      result.current.noteStop('ws')
      result.current.noteStop('ws')
      result.current.noteStop('ws2')
    })
    rerender(session(2))
    expect(result.current.releasing).toEqual(['ws','ws2'])
    let finish!: () => void
    api.getMyUsage.mockImplementationOnce(() => new Promise(resolve => { finish = () => resolve(session(1).usage) }))
    await act(() => vi.advanceTimersByTimeAsync(2500))
    rerender(session(1, 0, 'other'))
    await act(async () => { finish() })
    expect(result.current.releasing).toBeUndefined()
    expect(refresh).not.toHaveBeenCalled()
  })
  it('后台无请求，失败后有限重试，不假定资源已释放', async () => {
    const { result, api, refresh } = setup()
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    api.getMyUsage.mockRejectedValue(new Error('unavailable'))
    act(() => result.current.noteStop('ws'))
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(api.getMyUsage).not.toHaveBeenCalled()
    visibility.mockReturnValue('visible')
    await act(() => vi.advanceTimersByTimeAsync(60000))
    expect(api.getMyUsage).toHaveBeenCalledTimes(4)
    expect(refresh).not.toHaveBeenCalled()
    expect(result.current.releasing).toBeUndefined()
  })
})
