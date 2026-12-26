import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/transport'
import { refreshPortalData } from '../lib/refresh'
import { PortalProvider, usePortal } from '../portal/PortalProvider'
import profile from '../fixtures/me/me-basic.json'

const client = vi.hoisted(() => ({
  getMe: vi.fn(),
  setCsrfToken: vi.fn(),
  getMyUsage: vi.fn(),
  clearPreview: vi.fn(),
}))
const create = vi.hoisted(() => vi.fn())
vi.mock('../api', async () => ({
  ...(await vi.importActual<typeof import('../api')>('../api')),
  createPortalApi: create,
  readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
  clearPreviewMode: client.clearPreview,
}))
const student = { ...profile, csrf_token: 'fresh-form' }
const expired = new ApiError({ status: 401, code: 'UNAUTHENTICATED', message: 'expired' })
const forbidden = new ApiError({ status: 403, code: 'ACCESS_DENIED', message: 'not available' })
const unavailable = new ApiError({ status: 503, code: 'UNAVAILABLE', message: 'offline' })

function delayed<T>() {
  let resolve!: (value: T) => void
  const result = new Promise<T>((finish) => {
    resolve = finish
  })
  return { result, resolve }
}

function Probe() {
  const { api, me, sessionExpired, loading, logoutLocal, reload, logoutState, startLogout } = usePortal()
  return (
    <>
      <output>{loading ? 'loading' : sessionExpired ? 'expired' : (me?.subject.username ?? 'empty')}</output>
      <button onClick={() => void api.getMyUsage().catch(() => {})}>usage</button>
      <button onClick={logoutLocal}>logout</button>
      <button onClick={startLogout}>sign out</button>
      <span>{logoutState.status === 'error' ? logoutState.stage : logoutState.status}</span>
      <button onClick={reload}>read</button>
    </>
  )
}
async function start() {
  render(
    <PortalProvider>
      <Probe />
    </PortalProvider>,
  )
  expect(await screen.findByText(student.subject.username)).toBeVisible()
}
beforeEach(() => {
  vi.resetAllMocks()
  create.mockResolvedValue(client)
  client.getMe.mockResolvedValue(student)
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  sessionStorage.clear()
  localStorage.clear()
  vi.unstubAllGlobals()
})

describe('门户身份与异步请求', () => {
  it('读取会话尚未结束时，其他接口已确认过期，迟到的成功响应不能重开页面', async () => {
    await start()
    const old = delayed<typeof student>()
    client.getMe.mockReturnValueOnce(old.result)
    fireEvent.click(screen.getByText('read'))
    await waitFor(() => expect(client.getMe).toHaveBeenCalledTimes(2))
    client.getMyUsage.mockRejectedValueOnce(expired)
    fireEvent.click(screen.getByText('usage'))
    await screen.findByText('expired')
    await act(async () => old.resolve({ ...student, csrf_token: 'earlier-form' }))
    expect(screen.getByText('expired')).toBeVisible()
    expect(client.setCsrfToken).toHaveBeenLastCalledWith('')
    expect(client.setCsrfToken).not.toHaveBeenCalledWith('earlier-form')
  })

  it.each(['anotherTab', 'thisTab'])(
    '退出后忽略较晚完成的写操作所触发的刷新和旧页面定时器 %s',
    async (source) => {
      await start()
      if (source === 'thisTab') fireEvent.click(screen.getByText('logout'))
      else fireEvent(window, new StorageEvent('storage', { key: 'lab-portal.logout', newValue: 'test' }))
      await screen.findByText('expired')
      await act(async () => refreshPortalData())
      fireEvent.click(screen.getByText('read'))
      expect(client.getMe).toHaveBeenCalledTimes(1)
      expect(client.setCsrfToken).toHaveBeenLastCalledWith('')
      expect(screen.getByText('expired')).toBeVisible()
    },
  )

  it('首次读取没有结束就从另一页退出，不再卡在加载页', async () => {
    const old = delayed<typeof student>()
    client.getMe.mockReturnValueOnce(old.result)
    render(
      <PortalProvider>
        <Probe />
      </PortalProvider>,
    )
    await waitFor(() => expect(client.getMe).toHaveBeenCalledTimes(1))
    fireEvent(window, new StorageEvent('storage', { key: 'lab-portal.logout', newValue: 'test' }))
    await act(async () => old.resolve(student))
    expect(screen.getByText('expired')).toBeVisible()
    expect(client.setCsrfToken).not.toHaveBeenCalledWith(student.csrf_token)
  })

  it('单项权限不足不会退出，身份本身失效必须清空原身份和表单授权', async () => {
    await start()
    client.getMyUsage.mockRejectedValueOnce(forbidden)
    await act(async () => {
      fireEvent.click(screen.getByText('usage'))
    })
    expect(screen.getByText(student.subject.username)).toBeVisible()
    client.getMe.mockRejectedValueOnce(forbidden)
    await act(async () => refreshPortalData())
    expect(screen.queryByText(student.subject.username)).toBeNull()
    expect(client.setCsrfToken).toHaveBeenLastCalledWith('')
  })

  it('临时离线不清空原页面，较新的刷新胜过较慢的旧请求', async () => {
    await start()
    client.getMe.mockRejectedValueOnce(unavailable)
    await act(async () => refreshPortalData())
    expect(screen.getByText(student.subject.username)).toBeVisible()
    expect(client.setCsrfToken).toHaveBeenLastCalledWith(student.csrf_token)
    const old = delayed<typeof student>()
    client.getMe.mockReturnValueOnce(old.result).mockResolvedValueOnce({ ...student, csrf_token: 'after-save' })
    fireEvent.click(screen.getByText('read'))
    await act(async () => refreshPortalData())
    await act(async () => old.resolve({ ...student, csrf_token: 'before-save' }))
    expect(client.setCsrfToken).toHaveBeenLastCalledWith('after-save')
    expect(screen.getByText(student.subject.username)).toBeVisible()
  })

  it('上一个账号的迟到错误不能清除新会话', async () => {
    await start()
    const old = delayed<void>()
    client.getMyUsage.mockReturnValueOnce(
      old.result.then(() => {
        throw expired
      }),
    )
    fireEvent.click(screen.getByText('usage'))
    client.getMe.mockResolvedValueOnce({
      ...student,
      subject: { ...student.subject, username: 'next', coder_user_id: 'second-user' },
      csrf_token: 'next-form',
    })
    await act(async () => refreshPortalData())
    expect(screen.getByText('next')).toBeVisible()
    await act(async () => old.resolve())
    expect(screen.getByText('next')).toBeVisible()
    expect(client.setCsrfToken).toHaveBeenLastCalledWith('next-form')
  })

  it('初始化失败能重新连接，未加载客户端前不读账号', async () => {
    create.mockRejectedValueOnce(new Error('mock initialization failure'))
    render(
      <PortalProvider>
        <Probe />
      </PortalProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: '重试' }))
    expect(await screen.findByText(student.subject.username)).toBeVisible()
    expect(create).toHaveBeenCalledTimes(2)
    expect(client.getMe).toHaveBeenCalledTimes(1)
  })
})

describe('分阶段退出', () => {
  it('Coder 已确认退出，配置暂不可用。仅重试剩余步骤，不重发退出、不恢复页面', async () => {
    await start()
    const first = delayed<Response>()
    const fetcher = vi.fn(async (url: string) => {
      if (url === '/') return new Response('<meta property="csrf-token" content="synthetic">')
      if (url === '/api/v2/users/logout') return first.result
      if (url === '/lab/identity-config.json') return new Response(null, { status: 503 })
      throw Error('unexpected destination')
    })
    vi.stubGlobal('fetch', fetcher)
    const signOut = screen.getByText('sign out')
    fireEvent.click(signOut)
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2))
    await act(async () => refreshPortalData())
    expect(screen.getByText('pending')).toBeVisible()
    fireEvent.click(signOut)
    await act(async () => first.resolve(new Response(null, { status: 200 })))
    await screen.findByText('config')
    expect(screen.getByText('expired')).toBeVisible()
    fireEvent.click(signOut)
    await screen.findByText('config')
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      '/',
      '/api/v2/users/logout',
      '/lab/identity-config.json',
      '/lab/identity-config.json',
    ])
    expect(client.clearPreview).toHaveBeenCalledTimes(1)
    expect(client.setCsrfToken).toHaveBeenLastCalledWith('')
  })
  it('退出请求无响应时结束等待，允许重试且不误报成功', async () => {
    await start()
    vi.useFakeTimers()
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise<Response>((_, reject) => {
            init.signal?.addEventListener('abort', () => reject(new Error('timeout')), { once: true })
          }),
      ),
    )
    fireEvent.click(screen.getByText('sign out'))
    await act(() => vi.advanceTimersByTimeAsync(15000))
    expect(screen.queryByText('pending')).toBeNull()
    expect(screen.getByText('coder')).toBeVisible()
    expect(client.clearPreview).not.toHaveBeenCalled()
    expect(screen.queryByText('expired')).toBeNull()
  })
})
