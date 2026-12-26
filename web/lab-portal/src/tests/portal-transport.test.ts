import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, LiveApi } from '../api/client'
import { errorCopy } from '../i18n/zh'

const send = vi.fn<typeof fetch>()
const api = new LiveApi()

beforeEach(() => {
  send.mockReset()
  vi.stubGlobal('fetch', send)
  api.setCsrfToken('test-only')
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('门户请求的完成条件', () => {
  it.each([null, '', '   ', 'null', 'false', '{}', '[]', '"ok"', '<html>upstream</html>'])(
    '拒绝缺少对象的成功回执 %j，不重复提交',
    async (body) => {
      send.mockResolvedValueOnce(new Response(body, { status: body === null ? 204 : 200 }))
      await expect(api.requestMyHomeBackup('request')).rejects.toMatchObject({
        status: body === null ? 204 : 200,
        code: 'UNAVAILABLE',
        uncertainWrite: true,
      })
      expect(send).toHaveBeenCalledTimes(1)
    },
  )

  it('空正文不能代替个人信息', async () => {
    send.mockResolvedValueOnce(new Response('', { status: 200 }))
    await expect(api.getMe()).rejects.toMatchObject({ code: 'UNAVAILABLE', uncertainWrite: false })
  })

  it('写入后响应中断提示先检查结果，不泄露原始异常', async () => {
    const response = new Response()
    vi.spyOn(response, 'text').mockRejectedValue(new Error('private transport data'))
    send.mockResolvedValueOnce(response)
    const reason = await api.requestMyHomeBackup('key').catch((error: unknown) => error)
    expect(reason).toBeInstanceOf(ApiError)
    expect(reason).toMatchObject({ status: 0, code: 'NETWORK', uncertainWrite: true })
    expect(errorCopy(reason as ApiError).body).toContain('核对')
    expect(JSON.stringify(reason)).not.toContain('private')
    expect(send).toHaveBeenCalledTimes(1)
  })

  it.each([401, 403])('读取被拒绝且响应中断，仍保留 %i', async (status) => {
    const response = new Response('', { status })
    vi.spyOn(response, 'text').mockRejectedValue(new Error('stream interrupted'))
    send.mockResolvedValueOnce(response)
    await expect(api.getMe()).rejects.toMatchObject({ status, uncertainWrite: false })
  })

  it('错误页的拒绝状态仍触发权限或会话提示', async () => {
    send.mockResolvedValueOnce(new Response('forbidden', { status: 403 }))
    await expect(api.getMe()).rejects.toMatchObject({ status: 403, code: 'ACCESS_DENIED' })
    send.mockResolvedValueOnce(new Response(null, { status: 401 }))
    await expect(api.getMe()).rejects.toMatchObject({ status: 401, code: 'UNAUTHENTICATED' })
  })

  it('未收到响应头时有等待上限，不自动重发', async () => {
    vi.useFakeTimers()
    send.mockImplementationOnce(
      async (_, init) =>
        new Promise<Response>((_, reject) => {
          init!.signal!.addEventListener('abort', () => reject(new Error('timed out')))
        }),
    )
    const outcome = expect(api.getMe()).rejects.toMatchObject({ code: 'NETWORK', uncertainWrite: false })
    await vi.advanceTimersByTimeAsync(45_000)
    await outcome
    expect(send).toHaveBeenCalledTimes(1)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('收到响应头后正文中断也受同一时限控制', async () => {
    vi.useFakeTimers()
    send.mockImplementationOnce(async (_, init) => {
      const response = new Response()
      vi.spyOn(response, 'text').mockImplementation(
        () =>
          new Promise<string>((_, reject) => {
            init!.signal!.addEventListener('abort', () => reject(new Error('late')))
          }),
      )
      return response
    })
    const outcome = expect(api.requestMyHomeBackup('key')).rejects.toMatchObject({
      code: 'NETWORK',
      uncertainWrite: true,
    })
    await vi.advanceTimersByTimeAsync(45_000)
    await outcome
    expect(send).toHaveBeenCalledTimes(1)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('手动取消上传会终止数据请求并移除定时器', async () => {
    vi.useFakeTimers()
    const caller = new AbortController()
    send.mockImplementationOnce(
      async (_, init) =>
        new Promise<Response>((_, reject) => {
          init!.signal!.addEventListener('abort', () => reject(new Error('aborted')))
        }),
    )
    const remove = vi.spyOn(caller.signal, 'removeEventListener')
    const result = api.uploadPersonalImageChunk('id', 0, new Blob(), 'digest', 'key', caller.signal)
    await vi.advanceTimersByTimeAsync(50_000)
    caller.abort()
    await expect(result).rejects.toMatchObject({ name: 'AbortError' })
    expect(send.mock.calls[0]![1]?.signal?.aborted).toBe(true)
    expect(remove).toHaveBeenCalledTimes(1)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('两个会话并发请求时只携带各自会话的校验信息', async () => {
    const second = new LiveApi()
    second.setCsrfToken('new-user')
    send.mockImplementation(async () => new Response('{"status":"PENDING"}'))
    await Promise.all([api.requestMyHomeBackup('first'), second.requestMyHomeBackup('second')])
    expect(send.mock.calls.map(([, opts]) => new Headers(opts?.headers).get('X-Lab-CSRF'))).toEqual([
      'test-only',
      'new-user',
    ])
    api.setCsrfToken(null)
    await expect(api.requestMyHomeBackup('after')).rejects.toMatchObject({ status: 401 })
    expect(send).toHaveBeenCalledTimes(2)
  })

  it('已经取消的上传不再发起请求', async () => {
    const caller = new AbortController()
    caller.abort()
    await expect(
      api.uploadPersonalImageChunk('id', 0, new Blob(), 'digest', 'key', caller.signal),
    ).rejects.toMatchObject({ name: 'AbortError' })
    expect(send).not.toHaveBeenCalled()
  })
})
