import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, LiveApi } from '../api/client'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('LiveApi', () => {
  const fetchMock = vi.fn<typeof fetch>()

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock)
    fetchMock.mockReset()
    window.history.replaceState(null, '', '/lab/')
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('uses the same-origin cookie and repeated query parameters', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { items: [] }))
    const api = new LiveApi()
    await api.listMyRequests({ status: ['PENDING', 'APPROVED'], limit: 10 })

    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('/api/v2/lab/platform/requests?status=PENDING&status=APPROVED&limit=10')
    expect(init?.credentials).toBe('include')
    expect(init?.method).toBe('GET')
    const headers = init?.headers as Record<string, string>
    expect(headers['X-Lab-CSRF']).toBeUndefined()
  })

  it('sends the Lab CSRF token on writes but never a Coder token', async () => {
    fetchMock.mockResolvedValue(jsonResponse(201, { id: 'x' }))
    const api = new LiveApi()
    api.setCsrfToken('lab-csrf-value')
    await api.createRequest(
      {
        pool: 'cpu',
        spec: { cpu_millicores: 1000, memory_bytes: 1024 ** 3, gpu_standard: 0, gpu_premium: 0 },
        duration_seconds: 3600,
        reason: 'test',
      },
      'idem-key-123',
    )
    const [, init] = fetchMock.mock.calls[0]!
    const headers = init?.headers as Record<string, string>
    expect(headers['X-Lab-CSRF']).toBe('lab-csrf-value')
    expect(headers['Idempotency-Key']).toBe('idem-key-123')
    expect(headers['Coder-Session-Token']).toBeUndefined()
    expect(JSON.stringify(headers)).not.toContain('coder_session_token')
  })

  it('refuses to send a write without a CSRF token', async () => {
    const api = new LiveApi()
    await expect(api.cancelRequest('id', '', 'idem-key-123')).rejects.toMatchObject({
      code: 'UNAUTHENTICATED',
      status: 401,
    })
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('maps an Error body with request id and code', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(403, { code: 'ACCESS_DENIED', message: 'Platform Admin permission is required.', request_id: 'req-1' }),
    )
    const api = new LiveApi()
    const error = await api.adminListUsers().catch((reason: unknown) => reason)
    expect(error).toBeInstanceOf(ApiError)
    const apiError = error as ApiError
    expect(apiError.status).toBe(403)
    expect(apiError.code).toBe('ACCESS_DENIED')
    expect(apiError.requestId).toBe('req-1')
  })

  it('maps a network failure to a retryable UNAVAILABLE error instead of fixture data', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    const api = new LiveApi()
    const error = (await api.getMe().catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(0)
    expect(error.code).toBe('NETWORK')
    expect(error.retryable).toBe(true)
  })

  it('never asks to stop a job when revoking an unused grant', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { id: 'grant-1', state: 'REVOKED' }))
    const api = new LiveApi()
    api.setCsrfToken('lab-csrf-value')
    await api.revokeGrant('grant-1', 'no longer needed', 'idem-key-9999')
    const [, init] = fetchMock.mock.calls[0]!
    expect(init?.body).toBe(JSON.stringify({ reason: 'no longer needed' }))
  })

  it('sends both stop consent and the exact training that was confirmed', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { id: 'grant-1', state: 'REVOKED' }))
    const api = new LiveApi()
    api.setCsrfToken('lab-csrf-value')
    await api.revokeGrant('grant-1', 'duplicate', 'idem-job-1234', 'job-1')
    const [, init] = fetchMock.mock.calls[0]!
    expect(JSON.parse(String(init?.body))).toEqual({ reason: 'duplicate', stop_running: true, training_id: 'job-1' })
  })

  it('keeps the 409 replay body available to the request form', async () => {
    const replay = { id: 'existing', status: 'PENDING', pool: 'cpu' }
    fetchMock.mockResolvedValue(jsonResponse(409, replay))
    const api = new LiveApi()
    api.setCsrfToken('lab-csrf-value')
    const error = (await api
      .createRequest(
        {
          pool: 'cpu',
          spec: { cpu_millicores: 1000, memory_bytes: 1024 ** 3, gpu_standard: 0, gpu_premium: 0 },
          duration_seconds: 3600,
          reason: 'test',
        },
        'idem-key-123',
      )
      .catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(409)
    expect(error.body).toEqual(replay)
  })
})
