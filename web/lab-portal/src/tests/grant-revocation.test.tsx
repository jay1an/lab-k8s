import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import type { Grant } from '../api/types'
import { AdminGrantsPage } from '../pages/admin/AdminGrantsPage'
import { refreshPortalData } from '../lib/refresh'

const subject = { coder_user_id: 'member', username: 'tester', display_name: '学生甲' }
const stop = '停止训练并撤销'
const unchanged = '撤销授权'
const grant: Grant = {
  id: 'grant',
  request_id: 'request',
  subject_id: subject.coder_user_id,
  state: 'ACTIVE',
  uses_consumed: 0,
  run_seconds: 300,
  valid_from: '2024-01-01T00:00:00Z',
  created_at: '2024-01-01T00:00:00Z',
  valid_until: '2099-01-01T00:00:00Z',
  spec: {
    pool: 'gpu-standard',
    gpu_scope: 'training',
    gpu_tier: 'standard',
    max_concurrent: 1,
    max_uses: 1,
    max_spec: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 1, gpu_premium: 0 },
  },
}
const running: Grant = {
  ...grant,
  state: 'IN_USE',
  uses_consumed: 1,
  active_training_id: 'job-1',
  dispatched_at: '2026-01-02T03:04:05Z',
  run_deadline: '2026-01-02T03:09:05Z',
}
let current: Grant
const api = {
  listGPUTypes: async () => ({ items: [] }),
  adminListUsers: async () => ({ items: [{ subject }] }),
  adminListGrants: vi.fn(async () => ({ items: [current] })),
  revokeGrant: vi.fn(async (_id: string, _reason: string, _key: string, _trainingId?: string): Promise<Grant> => {
    current = { ...current, state: 'REVOKED' }
    return current
  }),
}
vi.mock('../portal/PortalProvider', () => ({
  usePortal: () => ({ api, me: { subject: { is_admin: true, coder_user_id: 'reviewer' } } }),
}))

beforeEach(() => {
  vi.clearAllMocks()
  current = grant
})
afterEach(cleanup)

async function openRow() {
  fireEvent.click(await screen.findByRole('button', { name: '撤销' }))
  const dialog = within(await screen.findByRole('dialog'))
  fireEvent.change(dialog.getByRole('textbox'), { target: { value: '  收回临时授权  ' } })
  return dialog
}

async function visit(row = grant) {
  current = row
  render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AdminGrantsPage />
    </MemoryRouter>,
  )
  fireEvent.click(screen.getByRole('button', { name: '全部' }))
  return openRow()
}

describe('grant revocation confirmation', () => {
  it('invalidates an unused approval dialog when dispatch wins, even under the All filter', async () => {
    const dialog = await visit()
    const button = dialog.getByRole('button', { name: unchanged })
    expect(button).toBeEnabled()
    current = running
    act(refreshPortalData)
    await dialog.findByText(/授权状态已变更/)
    expect(button).toBeDisabled()
    fireEvent.click(button)
    expect(api.revokeGrant).not.toHaveBeenCalled()
    fireEvent.click(dialog.getByRole('button', { name: '取消' }))
    const fresh = await openRow()
    expect(fresh.getByText(/这次训练将停止/)).toBeVisible()
    fireEvent.click(fresh.getByRole('button', { name: stop }))
    await screen.findByText(/已撤销.*学生甲/)
    expect(api.revokeGrant).toHaveBeenCalledWith(grant.id, '收回临时授权', expect.any(String), 'job-1')
    expect(api.revokeGrant).toHaveBeenCalledTimes(1)
  })

  it('compares the actual job on shared grants even while the state stays active', async () => {
    const shared: Grant = {
      ...grant,
      active_training_id: 'job-1',
      spec: { ...grant.spec, gpu_scope: 'tier_extra', max_uses: 10 },
    }
    const dialog = await visit(shared)
    const button = dialog.getByRole('button', { name: stop })
    current = { ...shared, active_training_id: 'job-2' }
    act(refreshPortalData)
    await dialog.findByText(/授权状态已变更/)
    expect(button).toBeDisabled()
    expect(api.revokeGrant).not.toHaveBeenCalled()
  })

  it('does not auto-retry a server-side conflict, even if the next list is stale', async () => {
    api.revokeGrant.mockRejectedValueOnce(
      new ApiError({
        status: 409,
        code: 'CONFLICT',
        message: 'race',
        details: { reason: 'grant_training_changed' },
      }),
    )
    const dialog = await visit()
    const button = dialog.getByRole('button', { name: unchanged })
    fireEvent.click(button)
    await dialog.findByText(/授权状态已变更/)
    expect(button).toBeDisabled()
    fireEvent.click(button)
    expect(api.revokeGrant).toHaveBeenCalledTimes(1)
    expect(api.revokeGrant.mock.calls[0]?.[3]).toBeUndefined()
  })

  it('reuses the request key after a transport failure only for the same reason and target', async () => {
    const lose = () => new ApiError({ status: 0, code: 'NETWORK', message: 'offline', uncertainWrite: true })
    api.revokeGrant.mockRejectedValueOnce(lose()).mockRejectedValueOnce(lose())
    const dialog = await visit()
    const button = dialog.getByRole('button', { name: unchanged })
    for (let count = 1; count <= 2; count++) {
      const before = api.adminListGrants.mock.calls.length
      fireEvent.click(button)
      await waitFor(() => expect(api.adminListGrants.mock.calls.length).toBeGreaterThan(before))
      await waitFor(() => expect(button).toBeEnabled())
      expect(api.revokeGrant).toHaveBeenCalledTimes(count)
    }
    const key = api.revokeGrant.mock.calls[0]![2]
    expect(api.revokeGrant.mock.calls[1]![2]).toBe(key)
    fireEvent.change(dialog.getByRole('textbox'), { target: { value: '重复申请' } })
    fireEvent.click(button)
    await screen.findByText(/已撤销.*学生甲/)
    expect(api.revokeGrant.mock.calls[2]![2]).not.toBe(key)
  })
})
