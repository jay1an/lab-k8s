import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import { useAsync } from '../hooks/useAsync'

afterEach(cleanup)

describe('保存回执只更新发起写入时的那次读取', () => {
  const cached = { value: 1 }
  const saved = { value: 2 }

  it('立即展示已确认的保存结果，后续刷新即便返回同一缓存对象也以读取为准', async () => {
    const loader = vi.fn(async () => cached)
    const { result } = renderHook(() => useAsync(loader, []))
    await waitFor(() => expect(result.current.data).toBe(cached))
    const first = result.current.confirm
    act(() => first(saved))
    expect(result.current.data).toBe(saved)
    act(() => result.current.reload())
    await waitFor(() => expect(result.current.data).toBe(cached))
    act(() => first(saved))
    expect(result.current.data).toBe(cached)
    expect(loader).toHaveBeenCalledTimes(2)
  })

  it.each([401, 403])('读取已返回 %d，迟到的保存回执不能恢复旧账号信息', async (status) => {
    const loader = vi.fn(async () => cached)
    const { result } = renderHook(() => useAsync(loader, []))
    await waitFor(() => expect(result.current.data).toBe(cached))
    const first = result.current.confirm
    const denied = new ApiError({ status, code: 'ACCESS_DENIED', message: 'denied' })
    loader.mockRejectedValueOnce(denied)
    act(() => result.current.reload())
    await waitFor(() => expect(result.current.error).toBe(denied))
    act(() => first(saved))
    expect(result.current.data).toBeNull()
    expect(result.current.error).toBe(denied)
  })

  it('切换账号后拒绝上一次会话的回执', async () => {
    const { result, rerender } = renderHook((who: string) => useAsync(async () => cached, [who], who), {
      initialProps: 'student-1',
    })
    await waitFor(() => expect(result.current.data).toBe(cached))
    const first = result.current.confirm
    rerender('student-2')
    expect(result.current.data).toBeNull()
    await waitFor(() => expect(result.current.data).toBe(cached))
    act(() => first(saved))
    expect(result.current.data).toBe(cached)
  })
})
