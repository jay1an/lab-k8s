import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import observed from '../fixtures/r13-observed-state.json'
import App from '../App'

const state = vi.hoisted(() => ({ api: {} as object }))
vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  createPortalApi: async () => state.api,
  readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
}))

const admin = observed.admin_users.find((u) => u.subject.username === 'r8-admin')!
const pending = { backup_id: 't1', status: 'PENDING', trigger: 'manual', created_at: '2026-11-19T02:00:00Z' }

function openDisk(status: 'PROVISIONING' | 'READY', active: typeof pending | null) {
  window.history.replaceState({}, '', '/lab/storage')
  const me = {
    ...admin,
    subject: { ...admin.subject, is_admin: true },
    csrf_token: 'qa',
    pools: [],
    grants: [],
    home: { ...admin.home, status, quota: { ...admin.home.quota, configured: true } },
  }
  const request = vi.fn(async () => pending)
  state.api = {
    getMe: async () => me,
    setCsrfToken: vi.fn(),
    getMeta: vi.fn(),
    getMyHomeBackupSettings: async () => ({
      enabled: true,
      frequency: 'daily',
      last_attempt_at: '2026-11-19T01:00:00Z',
      last_success_at: null,
      target_configured: true,
      target_state: 'READY',
    }),
    getMyHomeBackupStatus: async () => ({ items: active ? [active] : [], active, latest: null }),
    requestMyHomeBackup: request,
  }
  render(<App />)
  return request
}
afterEach(cleanup)

describe('首次使用个人盘', () => {
  it.each(['PROVISIONING', 'READY'] as const)('%s 缺少容量样本时如实显示，排队不能重复提交', async (status) => {
    const request = openDisk(status, pending)
    expect(await screen.findByRole('heading', { name: '个人磁盘', level: 1 })).toBeVisible()
    if (status === 'PROVISIONING') {
      expect((await screen.findAllByText('未知')).length).toBeGreaterThan(0)
    } else {
      expect(await screen.findByText('暂无用量记录')).toBeVisible()
    }
    expect(screen.queryByRole('meter', { name: '个人盘使用量' })).toBeNull()
    expect(screen.getByText(/你的工作区共用这块盘/)).toBeVisible()
    expect(await screen.findByText(/排队中/)).toBeVisible()
    expect(screen.queryByText(/^上次成功 /)).toBeNull()
    expect(screen.queryByText('0 B')).toBeNull()
    expect(screen.getByRole('button', { name: '立即备份' })).toBeDisabled()
    expect(request).not.toHaveBeenCalled()
  })

  it('个人盘就绪且无历史任务时可首次手动备份', async () => {
    const request = openDisk('READY', null)
    const button = await screen.findByRole('button', { name: '立即备份' })
    expect(button).toBeEnabled()
    fireEvent.click(button)
    await waitFor(() => expect(request).toHaveBeenCalledTimes(1))
    expect(await screen.findByText(/排队中/)).toBeVisible()
    expect(button).toBeDisabled()
  })
})
