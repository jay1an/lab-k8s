import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import observed from '../fixtures/r13-observed-state.json'
import ready from '../fixtures/r21/home-longhorn-ready.json'
import type { Home } from '../api/types'

const state = vi.hoisted(() => ({ api: null as any }))
vi.mock('../api', async () => ({
  ...await vi.importActual<typeof import('../api')>('../api'),
  createPortalApi: vi.fn(async () => state.api),
  readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
}))
import App from '../App'
import { HomeCard } from '../components/HomeCard'

const base = observed.admin_users.find(u => u.subject.username === 'r8-admin')!
const me = { ...base, subject: { ...base.subject, is_admin: false }, csrf_token: 'qa',
  grants: [], home: { ...base.home, status: 'READY', quota: { ...base.home.quota, configured: true } },
  pools: [{ id: 'cpu', open: true, requires_approval_for: [], max_lease_seconds: 86400 }],
  usage: { limits: { cpu_millicores: 2000, memory_bytes: 4 * 1024 ** 3, max_workspaces: 2 },
    usage: { cpu_millicores: 2000, memory_bytes: 4 * 1024 ** 3, workspaces: 2 },
    reserved: { cpu_millicores: 0, memory_bytes: 0 },
    effective: { cpu_millicores: 0, memory_bytes: 0 }, usage_source: 'ledger' } }
const settings = { enabled: true, frequency: 'daily', last_attempt_at: null, last_success_at: null, target_configured: true, target_state: 'READY' }
const latest = { backup_id: 'b1', status: 'READY', trigger: 'manual', consistency_mode: 'snapshot',
  created_at: '2026-11-26T08:18:00Z', source_snapshot_at: '2026-11-26T08:18:33Z' }

beforeEach(() => {
  window.history.replaceState({}, '', '/lab/storage')
  state.api = { getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(),
    listGPUTypes: vi.fn(async () => ({ items: [] })), createRequest: vi.fn(),
    getMyHomeBackupSettings: vi.fn(async () => settings),
    getMyHomeBackupStatus: vi.fn(async () => ({ items: [latest], active: null, latest })),
    updateMyHomeBackupSettings: vi.fn(async () => settings), requestMyHomeBackup: vi.fn(), }
})
afterEach(cleanup)

it('ordinary user sees the single personal disk title', () => {
  render(<HomeCard home={ready as unknown as Home} limitBytes={1024 ** 3} />)
  expect(screen.getByRole('heading', { name: '个人磁盘', exact: true })).toBeInTheDocument()
})

it('completed latest backup retains its snapshot time without an active task', async () => {
  render(<App />)
  await screen.findByText('最近：已完成')
  const expected = new Date(latest.source_snapshot_at).toLocaleString('zh-CN', { timeZoneName: 'short' })
  expect(screen.getByText('快照时刻').parentElement).toHaveTextContent(expected)
})

it('manual frequency cannot be saved with automatic backups enabled', async () => {
  render(<App />)
  const select = await screen.findByLabelText('允许频率')
  fireEvent.change(select, { target: { value: 'manual' } })
  fireEvent.click(screen.getByRole('button', { name: '保存备份设置' }))
  await waitFor(() => expect(state.api.updateMyHomeBackupSettings).toHaveBeenCalled())
  expect(state.api.updateMyHomeBackupSettings.mock.calls[0][0]).toMatchObject({ enabled: false, frequency: 'manual' })
})

it('direct CPU renders guidance immediately without a purpose or approval form', async () => {
  window.history.replaceState({}, '', '/lab/requests/new?pool=cpu')
  render(<App />)
  await screen.findByText('账号资源占用')
  expect(screen.getByText('CPU 池无需审批')).toBeInTheDocument()
  expect(screen.queryByLabelText(/申请用途|用途/)).not.toBeInTheDocument()
  expect(state.api.createRequest).not.toHaveBeenCalled()
})

it('unavailable disk metrics never render residual numbers or a usage bar', () => {
  const home = { ...ready, disk_usage: { status: 'unavailable', total_bytes: 1024 ** 3,
    used_bytes: 16 * 1024 ** 2, available_bytes: 1008 * 1024 ** 2, observed_at: null } } as unknown as Home
  render(<HomeCard home={home} limitBytes={1024 ** 3} />)
  expect(screen.queryByLabelText('个人磁盘已用')).not.toBeInTheDocument()
  expect(screen.getByText('已用').parentElement).toHaveTextContent('未知')
})

it('a closed CPU pool cannot be presented as directly available', async () => {
  state.api.getMe.mockResolvedValue({ ...me, pools: [{ ...me.pools[0], open: false, closed_reason: '维护中' }] })
  window.history.replaceState({}, '', '/lab/requests/new?pool=cpu')
  render(<App />)
  await screen.findByRole('heading', { name: '新建申请' })
  expect(screen.queryByText('CPU 池无需审批')).not.toBeInTheDocument()
  expect(screen.getByText('维护中')).toBeInTheDocument()
  expect(state.api.createRequest).not.toHaveBeenCalled()
})

it('missing account usage is unknown rather than zero in the direct CPU guide', async () => {
  state.api.getMe.mockResolvedValue({ ...me, usage: { ...me.usage, usage: null, reserved: null, effective: null, usage_source: 'unknown' } })
  window.history.replaceState({}, '', '/lab/requests/new?pool=cpu')
  render(<App />)
  await screen.findByText('账号资源占用')
  expect(screen.getByText('CPU 已占').parentElement).toHaveTextContent('未知')
  expect(screen.getByText('内存已占').parentElement).toHaveTextContent('未知')
})
