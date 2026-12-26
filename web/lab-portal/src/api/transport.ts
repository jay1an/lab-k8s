import type { ErrorCode } from './types'

export const DEFAULT_API_BASE = '/api/v2/lab/platform'

export class ApiError extends Error {
  readonly status: number
  readonly code: ErrorCode | 'NETWORK'
  readonly requestId?: string
  readonly details?: Record<string, unknown>
  readonly retryable: boolean
  readonly uncertainWrite: boolean
  /** Parsed JSON body, kept for 409 replay responses and structured details. */
  readonly body: unknown

  constructor(options: {
    status: number
    code: ErrorCode | 'NETWORK'
    message: string
    requestId?: string
    details?: Record<string, unknown>
    retryable?: boolean
    uncertainWrite?: boolean
    body?: unknown
  }) {
    super(options.message)
    this.name = 'ApiError'
    this.status = options.status
    this.code = options.code
    this.requestId = options.requestId
    this.details = options.details
    this.retryable = options.retryable ?? (options.status === 0 || options.status >= 500)
    this.uncertainWrite = options.uncertainWrite ?? false
    this.body = options.body
  }
}

export type QueryValue = string | number | boolean | null | undefined | Array<string | number>

function buildUrl(base: string, path: string, query?: Record<string, QueryValue>): string {
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost'
  const url = new URL(base.replace(/\/$/, '') + path, origin)
  if (query) {
    for (const [key, raw] of Object.entries(query)) {
      if (raw === undefined || raw === null) continue
      const values = Array.isArray(raw) ? raw : [raw]
      for (const value of values) {
        if (value === '') continue
        url.searchParams.append(key, String(value))
      }
    }
  }
  // Keep same-origin requests relative for the browser; absolute bases are
  // used by the live integration test and need the origin preserved.
  return /^https?:/i.test(base) ? url.toString() : url.pathname + url.search
}

type Method = 'GET' | 'POST' | 'PATCH' | 'PUT'

interface Options {
  query?: Record<string, QueryValue>
  body?: unknown
  rawBody?: BodyInit
  contentType?: string
  extraHeaders?: Record<string, string>
  idempotencyKey?: string
  sensitive?: boolean
  signal?: AbortSignal
}

// Policy has a 30 s write timeout. Allow for the gateway and the response
// body. An image chunk may still be travelling before Policy receives it.
const RESPONSE_MS = 45_000
const CHUNK_MS = 5 * 60_000

type JsonObject = Record<string, unknown>

function isObject(value: unknown): value is JsonObject {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

function decode(text: string): JsonObject | null {
  try {
    const data: unknown = JSON.parse(text)
    return isObject(data) ? data : null
  } catch {
    return null
  }
}

function rejected(status: number, payload: JsonObject | null, write: boolean) {
  const fallback =
    status === 401
      ? 'UNAUTHENTICATED'
      : status === 403
        ? 'ACCESS_DENIED'
        : status >= 500 || !payload
          ? 'UNAVAILABLE'
          : 'INTERNAL'
  const code = typeof payload?.code === 'string' ? (payload.code as ErrorCode) : fallback
  return new ApiError({
    status,
    code,
    message: typeof payload?.message === 'string' ? payload.message : `Request failed with HTTP ${status}`,
    requestId: typeof payload?.request_id === 'string' ? payload.request_id : undefined,
    details: isObject(payload?.details) ? payload.details : undefined,
    retryable: typeof payload?.retryable === 'boolean' ? payload.retryable : undefined,
    uncertainWrite: write && status >= 500 && !payload,
    body: payload,
  })
}

function cancelled() {
  return new DOMException('Request cancelled', 'AbortError')
}

// Keep the deadline active while fetching the body. An interrupted error page
// still has an authoritative HTTP status (notably for expired sessions).
async function send(url: string, init: RequestInit, write: boolean, options: Options) {
  const caller = options.signal
  if (caller?.aborted) throw cancelled()
  const controller = new AbortController()
  const abort = () => controller.abort()
  const timer = setTimeout(abort, options.rawBody === undefined ? RESPONSE_MS : CHUNK_MS)
  caller?.addEventListener('abort', abort, { once: true })
  let response: Response | undefined
  let text: string
  try {
    response = await fetch(url, { ...init, signal: controller.signal })
    text = await response.text()
  } catch {
    if (response && !response.ok) throw rejected(response.status, null, write)
    if (caller?.aborted) throw cancelled()
    throw new ApiError({
      status: 0,
      code: 'NETWORK',
      message: 'The portal request did not complete.',
      uncertainWrite: write,
      retryable: true,
    })
  } finally {
    clearTimeout(timer)
    caller?.removeEventListener('abort', abort)
  }
  const data = decode(text)
  if (!response.ok) throw rejected(response.status, data, write)
  // All Lab endpoints return JSON objects, including acknowledgements.
  // Coder's no-content actions use their own transport in coderSession.ts.
  if (!data || (write && !Object.keys(data).length)) {
    throw new ApiError({
      status: response.status,
      code: 'UNAVAILABLE',
      message: 'Missing portal response.',
      uncertainWrite: write,
      retryable: true,
    })
  }
  return data
}

export class PortalTransport {
  private csrfToken: string | null = null

  constructor(private readonly base: string = DEFAULT_API_BASE) {}

  setCsrfToken(token: string | null) {
    this.csrfToken = token
  }

  async request<T>(method: Method, path: string, options: Options = {}): Promise<T> {
    const write = method !== 'GET'
    const headers: Record<string, string> = { Accept: 'application/json', ...options.extraHeaders }
    if (write) {
      if (!this.csrfToken) {
        throw new ApiError({
          status: 401,
          code: 'UNAUTHENTICATED',
          message: 'Session is not initialised.',
          retryable: false,
        })
      }
      headers['X-Lab-CSRF'] = this.csrfToken
    }
    if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey
    let body = options.rawBody
    if (body !== undefined) {
      if (options.contentType) headers['Content-Type'] = options.contentType
    } else if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json'
      body = JSON.stringify(options.body)
    }
    const url = buildUrl(this.base, path, options.query)
    return (await send(
      url,
      {
        method,
        headers,
        body,
        credentials: 'include',
        ...(options.sensitive && { mode: 'same-origin', redirect: 'error', cache: 'no-store' }),
      },
      write,
      options,
    )) as T
  }
}
