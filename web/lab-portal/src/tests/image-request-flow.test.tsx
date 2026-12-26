import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import observed from '../fixtures/r13-observed-state.json'

import App from '../App'

// Use the real session bootstrap and HTTP client against local responses.
const creates: Record<string, unknown>[] = []
const admin = observed.admin_users.find((u) => u.subject.username === 'r8-admin')!
const me = {
  ...admin,
  subject: { ...admin.subject, is_admin: true },
  csrf_token: 'review-only',
  pools: [],
  grants: [],
}

beforeEach(() => {
  creates.length = 0
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/meta'))
        return Response.json({ service: 'lab-policy', contract_version: '1.1.0', policy_version: 'review' })
      if (url.endsWith('/me')) return new Response(JSON.stringify(me), { status: 200 })
      if (url.endsWith('/image-requests') && init?.method === 'POST') {
        const body = JSON.parse(String(init.body))
        creates.push(body)
        if (!body.base_environment)
          return new Response(
            JSON.stringify({ code: 'VALIDATION_FAILED', message: 'base_environment is required' }),
            { status: 400 },
          )
        return new Response(JSON.stringify({ request_id: 'review-ticket', status: 'pending', ...body }), {
          status: 201,
        })
      }
      return new Response(JSON.stringify({ items: [] }), { status: 200 })
    }),
  )
  window.history.replaceState({}, '', '/lab/environments/request?mode=live')
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Environment requests through the portal session', () => {
  it('submits the supplemental requirements instead of silently dropping them', async () => {
    render(<App />)
    await screen.findByRole('heading', { name: '申请新环境或升级' })
    await waitFor(() => expect(screen.getByLabelText(/参考基础环境/)).toBeEnabled())
    fireEvent.change(screen.getByLabelText(/用途/), { target: { value: 'CUDA build' } })
    fireEvent.change(screen.getByLabelText(/软件与版本/), { target: { value: 'python 3.13' } })
    fireEvent.change(screen.getByLabelText(/参考基础环境/), { target: { value: 'cpu-dev' } })
    fireEvent.change(screen.getByLabelText(/补充说明/), {
      target: { value: 'need a specific system library for compilation' },
    })
    fireEvent.click(screen.getByRole('button', { name: '提交需求' }))
    await waitFor(() => expect(creates).toHaveLength(1))
    const calls = vi.mocked(fetch).mock.calls
    const sent = calls.filter(([, init]) => init?.method === 'POST')
    expect(sent).toHaveLength(1)
    expect(new Headers(sent[0][1]?.headers).get('X-Lab-CSRF')).toBe('review-only')
    expect(new Headers(sent[0][1]?.headers).has('Idempotency-Key')).toBe(true)
    expect(calls.filter(([url]) => String(url).endsWith('/me'))).toHaveLength(1)
    expect(await screen.findByText(/需求已提交/)).toBeVisible()
    expect(JSON.stringify(creates[0])).toContain('need a specific system library for compilation')
  })

  it('explains the required base before sending a predictably invalid request', async () => {
    render(<App />)
    await screen.findByRole('heading', { name: '申请新环境或升级' })
    await waitFor(() => expect(screen.getByRole('button', { name: '提交需求' })).toBeEnabled())
    fireEvent.change(screen.getByLabelText(/用途/), { target: { value: 'CPU development' } })
    fireEvent.change(screen.getByLabelText(/软件与版本/), { target: { value: 'python 3.13' } })
    fireEvent.click(screen.getByRole('button', { name: '提交需求' }))
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
    expect(creates, 'a missing required base must be handled by the form').toHaveLength(0)
  })

  it('does not display an API-not-connected banner when live API requests work', async () => {
    render(<App />)
    await screen.findByRole('heading', { name: '申请新环境或升级' })
    await waitFor(() =>
      expect(
        vi
          .mocked(fetch)
          .mock.calls.some(
            ([url, init]) =>
              String(url).endsWith('/image-requests') && (!init?.method || init.method === 'GET'),
          ),
      ).toBe(true),
    )
    await waitFor(() => expect(document.querySelector('.env-requests')).toBeNull())
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('button', { name: '提交需求' })).toBeEnabled()
  })
})
