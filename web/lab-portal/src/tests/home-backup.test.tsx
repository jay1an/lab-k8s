import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import observed from '../fixtures/r13-observed-state.json'
import { ApiError } from '../api'

const state = vi.hoisted(() => ({ api: null as any, ssdCalls: [] as string[] }))
vi.mock('../api', async () => {
  const actual = await vi.importActual<typeof import('../api')>('../api')
  return {
    ...actual,
    createPortalApi: vi.fn(async () => state.api),
    readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
  }
})
import App from '../App'

const admin = observed.admin_users.find((u) => u.subject.username === 'r8-admin')!
const me = {
  ...admin,
  subject: { ...admin.subject, is_admin: true },
  csrf_token: 'qa',
  pools: [],
  grants: [],
  home: {
    ...admin.home,
    status: 'READY',
    quota: { ...admin.home.quota, configured: true, hard_limit_bytes: 10 * 1024 ** 3, used_bytes: null },
  },
}
const settings = {
  enabled: true,
  frequency: 'daily',
  last_attempt_at: null,
  last_success_at: null,
  target_configured: true,
  target_state: 'READY',
}
const pending = { backup_id: 'b1', status: 'PENDING', trigger: 'manual', created_at: '2026-11-24T00:00:00Z' }
const failed = {
  backup_id: 'b2',
  status: 'FAILED',
  trigger: 'manual',
  created_at: '2026-11-24T01:00:00Z',
  error_message: 'backup failed',
}

beforeEach(() => {
  window.history.replaceState({}, '', '/lab/storage')
  state.ssdCalls = []
  state.api = {
    getMe: vi.fn(async () => me),
    setCsrfToken: vi.fn(),
    getMeta: vi.fn(),
    getMyHomeBackupSettings: vi.fn(async () => settings),
    getMyHomeBackupStatus: vi.fn(async () => ({ items: [], active: null, latest: null })),
    updateMyHomeBackupSettings: vi.fn(async () => settings),
    requestMyHomeBackup: vi.fn(async () => pending),
    getMySSDSyncSettings: vi.fn(async () => {
      state.ssdCalls.push('settings')
      return {}
    }),
    requestMySSDSync: vi.fn(async () => {
      state.ssdCalls.push('sync')
      return {}
    }),
  }
})
afterEach(cleanup)

describe('个人空间 Home 备份', () => {
  it('长备份不重叠请求，隐藏时暂停，切回后立即显示已完成且停止轮询', async () => {
    const summary = { ...settings, active: pending, latest: pending }
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    try {
      let finish!: (value: unknown) => void
      const delayed = new Promise((resolve) => {
        finish = resolve
      })
      const get = state.api.getMyHomeBackupSettings.mockResolvedValueOnce(summary).mockReturnValueOnce(delayed)
      render(<App />)
      await screen.findByText(/排队中/)
      await act(async () => {
        vi.advanceTimersByTime(5_001)
      })
      expect(get).toHaveBeenCalledTimes(2)
      await act(async () => {
        vi.advanceTimersByTime(20_000)
      })
      expect(get).toHaveBeenCalledTimes(2)
      await act(async () => {
        finish({ ...summary, active: { ...pending, status: 'RUNNING' } })
      })
      expect(screen.getByText(/备份中/)).toBeVisible()
      visibility.mockReturnValue('hidden')
      await act(async () => {
        vi.advanceTimersByTime(630_000)
      })
      expect(get).toHaveBeenCalledTimes(2)
      get.mockResolvedValue({ ...summary, active: null, latest: { ...pending, status: 'READY' } })
      visibility.mockReturnValue('visible')
      fireEvent(document, new Event('visibilitychange'))
      await waitFor(() => expect(screen.getByRole('button', { name: '立即备份' })).toBeEnabled())
      expect(get).toHaveBeenCalledTimes(3)
      await act(async () => {
        vi.advanceTimersByTime(11_000)
      })
      expect(get).toHaveBeenCalledTimes(3)
      expect(state.api.requestMyHomeBackup).not.toHaveBeenCalled()
    } finally {
      cleanup()
      visibility.mockRestore()
      vi.useRealTimers()
    }
  })

  it('权限失效后停止自动刷新，不再查询旧任务', async () => {
    const get = state.api.getMyHomeBackupSettings
      .mockResolvedValueOnce({ ...settings, active: null, latest: null })
      .mockRejectedValue(new ApiError({ status: 403, code: 'ACCESS_DENIED', message: 'stopped' }))
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: '立即备份' }))
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(screen.queryByRole('button', { name: '立即备份' })).toBeNull())
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    expect(get).toHaveBeenCalledTimes(2)
    expect(screen.queryByText(/排队中/)).toBeNull()
  })

  it('切换账号后旧记录迟到，不能写入新学生的页面', async () => {
    const first = me.subject.coder_user_id
    const second = crypto.randomUUID()
    let finish!: (value: unknown) => void
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, active: null, latest: null })
    state.api.getMyHomeBackupStatus.mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve
      }),
    )
    render(<App />)
    fireEvent.click(await screen.findByText('备份记录'))
    await waitFor(() => expect(state.api.getMyHomeBackupStatus).toHaveBeenCalledTimes(1))
    state.api.getMe.mockResolvedValue({ ...me, subject: { ...me.subject, coder_user_id: second } })
    fireEvent.click(screen.getByRole('button', { name: '刷新' }))
    await waitFor(() => expect(screen.getByText('备份记录').closest('details')?.open).toBe(false))
    await act(async () => {
      finish({ items: [{ ...failed, owner_id: first }], active: null, latest: failed })
    })
    expect(screen.queryByRole('list', { name: '手动备份记录' })).toBeNull()
    state.api.getMyHomeBackupStatus.mockResolvedValue({
      items: [{ ...failed, owner_id: first }],
      active: null,
      latest: failed,
    })
    fireEvent.click(screen.getByText('备份记录'))
    expect(await screen.findByText(/暂时无法读取备份记录/)).toBeVisible()
    expect(screen.queryByRole('list', { name: '手动备份记录' })).toBeNull()
  })

  it('手动历史只展开一次，显示可靠时间与结果，不回显任务编号或内部报错', async () => {
    const items = Array.from({ length: 6 }, (_, i) => ({
      ...failed,
      backup_id: 'hidden-id-' + i,
      error_message: 'internal exception',
    }))
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, active: null, latest: items[0] })
    state.api.getMyHomeBackupStatus.mockResolvedValue({ items, active: null, latest: items[0] })
    render(<App />)
    fireEvent.click(await screen.findByText('备份记录'))
    const list = await screen.findByRole('list', { name: '手动备份记录' })
    expect(list.children).toHaveLength(5)
    fireEvent.click(screen.getByRole('button', { name: /展开全部 6 条/ }))
    expect(list.children).toHaveLength(6)
    expect(list).toHaveTextContent('失败')
    expect(list).toHaveTextContent('2026')
    expect(list).not.toHaveTextContent(/hidden-id-|internal exception/)
    expect(state.api.getMyHomeBackupStatus).toHaveBeenCalledTimes(1)
  })

  it('额外计划有自己的回执时仍能关掉额外备份，并保留平台日备说明', async () => {
    const now = new Date().toISOString()
    const base = {
      ...settings,
      active: null,
      latest: null,
      frequency: 'weekly',
      scheduled: { platform_daily: false, state: 'success', last_success_at: now },
    }
    state.api.getMyHomeBackupSettings.mockResolvedValue(base)
    render(<App />)
    fireEvent.click(await screen.findByText('额外备份设置'))
    expect(screen.getByText('此设置不影响平台每日备份。')).toBeVisible()
    const select = screen.getByLabelText('备份频率')
    expect(select).toHaveValue('weekly')
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...base, frequency: 'manual', enabled: false })
    fireEvent.click(screen.getByRole('button', { name: '刷新' }))
    await waitFor(() => expect(select).toHaveValue('manual'))
    expect(screen.getByRole('button', { name: '保存备份设置' })).toBeDisabled()
  })

  it('旧历史响应不能盖过摘要里正在备份的任务，关闭记录时只取一次摘要', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      owner_id: me.subject.coder_user_id,
      active: pending,
      latest: pending,
    })
    render(<App />)
    const backup = await screen.findByRole('button', { name: '立即备份' })
    expect(backup).toBeDisabled()
    expect(screen.getByText(/排队中/)).toBeVisible()
    expect(state.api.getMyHomeBackupStatus).not.toHaveBeenCalled()
    expect(state.api.getMyHomeBackupSettings).toHaveBeenCalledTimes(1)
  })

  it('服务器已接受时，慢回读期间不能再点备份，最终按完成状态回显', async () => {
    const summary = { ...settings, active: null, latest: null, last_confirmed_success_at: null }
    let finish!: (value: unknown) => void
    const delayed = new Promise((resolve) => {
      finish = resolve
    })
    state.api.getMyHomeBackupSettings.mockResolvedValueOnce(summary).mockReturnValueOnce(delayed)
    render(<App />)
    const button = await screen.findByRole('button', { name: '立即备份' })
    fireEvent.click(button)
    await waitFor(() => expect(state.api.getMyHomeBackupSettings).toHaveBeenCalledTimes(2))
    expect(button).toBeDisabled()
    fireEvent.click(button)
    expect(state.api.requestMyHomeBackup).toHaveBeenCalledTimes(1)
    const completed_at = '2026-11-24T01:31:00Z'
    finish({
      ...summary,
      last_success_at: completed_at,
      last_confirmed_success_at: completed_at,
      latest: { ...pending, status: 'READY', completed_at },
    })
    expect(await screen.findByText(/手动备份已完成/)).toBeVisible()
    expect(screen.queryByText(/已提交备份任务/)).toBeNull()
    expect(button).toBeEnabled()
    expect(state.api.getMyHomeBackupStatus).not.toHaveBeenCalled()
  })

  it('提交回执中断后只回读状态，学生确认重试时沿用同一个请求号', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, active: null, latest: null })
    const send = state.api.requestMyHomeBackup.mockRejectedValueOnce(
      new ApiError({
        code: 'NETWORK',
        status: 0,
        message: 'network',
        uncertainWrite: true,
      }),
    )
    render(<App />)
    const button = await screen.findByRole('button', { name: '立即备份' })
    fireEvent.click(button)
    expect(await screen.findByText('暂时无法确认操作结果')).toBeVisible()
    await waitFor(() => expect(state.api.getMyHomeBackupSettings).toHaveBeenCalledTimes(2))
    expect(send).toHaveBeenCalledTimes(1)
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(button)
    expect(await screen.findByText(/排队中/)).toBeVisible()
    expect(send.mock.calls[1][0]).toBe(send.mock.calls[0][0])
    expect(screen.queryByText('暂时无法确认操作结果')).toBeNull()
  })

  it('已确认的任务不因换盘返回空记录而重新排队', async () => {
    const empty = { ...settings, active: null, latest: null }
    state.api.getMyHomeBackupSettings
      .mockResolvedValueOnce(empty)
      .mockResolvedValueOnce({ ...empty, latest: { ...pending, status: 'READY' } })
      .mockResolvedValue(empty)
    render(<App />)
    const button = await screen.findByRole('button', { name: '立即备份' })
    fireEvent.click(button)
    await screen.findByText('手动备份已完成')
    fireEvent.click(screen.getByRole('button', { name: '刷新' }))
    await waitFor(() => expect(screen.queryByText('手动备份已完成')).toBeNull())
    expect(screen.queryByText(/排队中/)).toBeNull()
    expect(screen.getByRole('button', { name: '立即备份' })).toBeEnabled()
  })

  it('摘要有本人结果，历史接口出错时仍能看日备和提交新任务', async () => {
    const now = new Date().toISOString()
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      active: null,
      latest: null,
      last_confirmed_success_at: now,
      scheduled: {
        platform_daily: true,
        state: 'success',
        last_success_at: now,
        observed_at: now,
      },
    })
    state.api.getMyHomeBackupStatus.mockRejectedValue(new Error('history'))
    render(<App />)
    const button = await screen.findByRole('button', { name: '立即备份' })
    expect(button).toBeEnabled()
    expect(state.api.getMyHomeBackupStatus).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('备份记录'))
    await waitFor(() => expect(state.api.getMyHomeBackupStatus).toHaveBeenCalledTimes(1))
    expect(await screen.findByText(/暂时无法读取备份记录/)).toBeVisible()
    expect(screen.getByText(/^上次成功 /)).toBeVisible()
    expect(button).toBeEnabled()
  })

  it('提交后立即回读，排队不刷新上次成功，且不调用旧 SSD 接口', async () => {
    render(<App />)
    fireEvent.click(await screen.findByText('备份记录'))
    expect(await screen.findByText('暂无手动备份记录')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: '立即备份' }))
    await waitFor(() => expect(state.api.requestMyHomeBackup).toHaveBeenCalledTimes(1))
    expect(state.api.getMyHomeBackupStatus).toHaveBeenCalled()
    expect(await screen.findByText(/排队中/)).toBeVisible()
    expect(screen.queryByText(/上次手动备份成功/)).toBeNull()
    expect(state.ssdCalls).toEqual([])
  })

  it('失败保留上次成功时间并可重试', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      last_success_at: '2026-11-20T00:00:00Z',
    })
    state.api.getMyHomeBackupStatus.mockResolvedValue({ items: [failed], active: null, latest: failed })
    render(<App />)
    expect(await screen.findByText(/上次手动备份失败/)).toBeInTheDocument()
    fireEvent.click(screen.getByText('备份记录'))
    expect(await screen.findByText(/上次手动备份成功 2026/)).toBeVisible()
    expect(screen.queryByText('暂无手动备份记录')).toBeNull()
    expect(screen.getByRole('button', { name: '立即备份' })).toBeEnabled()
  })

  it('未配置/服务不可用时禁用并要求先配置', async () => {
    state.api.getMyHomeBackupSettings.mockRejectedValue(
      new ApiError({ status: 404, code: 'NOT_FOUND', message: 'not configured' }),
    )
    render(<App />)
    expect(await screen.findByText('个人磁盘备份暂不可用')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '立即备份' })).not.toBeInTheDocument()
  })

  it('定时无新数据不宣称成功，定时与整体确认时间分开', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      last_confirmed_success_at: '2026-12-14T00:58:00Z',
      scheduled: {
        state: 'no_new_data',
        observed_at: '2026-12-14T02:00:00Z',
        completed_at: null,
        last_success_at: '2026-12-14T00:58:00Z',
        reason_code: 'longhorn_reports_no_new_data',
      },
    })
    render(<App />)
    await screen.findByText(/定时备份结果/)
    expect(document.querySelector('.backup-scheduled p')!.textContent).toContain('最近一次：无新数据')
    expect(screen.getByText(/本次没有新数据/)).toBeInTheDocument()
    expect(screen.getByText(/上次定时备份成功/)).toBeInTheDocument()
    expect(screen.getByText(/^上次成功 /)).toBeInTheDocument()
    expect(screen.queryByText(/本次备份成功/)).not.toBeInTheDocument()
  })

  it('定时失败保留上次成功；未知不推断成功', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      last_success_at: '2026-12-13T00:00:00Z',
      last_confirmed_success_at: '2026-12-13T00:00:00Z',
      scheduled: {
        state: 'failed',
        observed_at: '2026-12-14T02:00:00Z',
        completed_at: null,
        last_success_at: '2026-12-13T00:00:00Z',
      },
    })
    const first = render(<App />)
    await screen.findByText(/定时备份结果/)
    expect(document.querySelector('.backup-scheduled p')!.textContent).toContain('最近一次：失败')
    expect(screen.getByText(/定时备份失败/)).toBeInTheDocument()
    first.unmount()
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      scheduled: {
        state: 'unknown',
        observed_at: '2026-12-14T02:00:00Z',
        completed_at: null,
        last_success_at: null,
      },
    })
    render(<App />)
    await screen.findByText(/定时备份结果/)
    expect(document.querySelector('.backup-scheduled p')!.textContent).toContain('最近一次：未知')
    expect(screen.getByText(/暂未确认结果/)).toBeInTheDocument()
  })

  it('首次无结果和旧接口有清晰文案', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, scheduled: null })
    const first = render(<App />)
    expect(await screen.findByText(/尚未收到定时备份结果/)).toBeInTheDocument()
    first.unmount()
    state.api.getMyHomeBackupSettings.mockResolvedValue(settings)
    render(<App />)
    expect(await screen.findByText(/暂时无法查询定时备份/)).toBeInTheDocument()
  })

  it('刷新/换盘返回空结果时清空旧成功，失败后可恢复成功', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      last_confirmed_success_at: '2026-12-14T00:58:00Z',
      scheduled: {
        state: 'success',
        observed_at: '2026-12-14T02:00:00Z',
        completed_at: '2026-12-14T01:59:00Z',
        last_success_at: '2026-12-14T01:59:00Z',
      },
    })
    const first = render(<App />)
    await screen.findByText(/定时备份结果/)
    expect(document.querySelector('.backup-scheduled p')!.textContent).toContain('最近一次：成功')
    first.unmount()
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      last_confirmed_success_at: null,
      scheduled: null,
    })
    render(<App />)
    expect(await screen.findByText(/尚未收到定时备份结果/)).toBeInTheDocument()
    expect(screen.queryByText(/最近一次：成功/)).not.toBeInTheDocument()
    cleanup()
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      scheduled: {
        state: 'success',
        observed_at: '2026-12-14T03:00:00Z',
        completed_at: '2026-12-14T02:59:00Z',
        last_success_at: '2026-12-14T02:59:00Z',
      },
    })
    render(<App />)
    await screen.findByText(/定时备份结果/)
    expect(document.querySelector('.backup-scheduled p')!.textContent).toContain('最近一次：成功')
  })

  it('旧接口只有手动成功时不推断整体确认成功', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      last_success_at: '2026-12-12T00:00:00Z',
    })
    render(<App />)
    expect(await screen.findByText(/暂时无法查询上次成功时间/)).toBeInTheDocument()
    expect(screen.queryByText('暂无成功记录')).not.toBeInTheDocument()
    fireEvent.click(screen.getByText('备份记录'))
    expect(await screen.findByText(/上次手动备份成功 2026/)).toBeVisible()
  })

  it('显式 null 的确认成功与有值区分', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_confirmed_success_at: null })
    const first = render(<App />)
    expect(await screen.findByText('暂无成功记录')).toBeInTheDocument()
    first.unmount()
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      last_confirmed_success_at: '2026-12-14T00:58:00Z',
      scheduled: null,
    })
    render(<App />)
    expect(await screen.findByText(/2026/)).toBeInTheDocument()
  })
  it('自动备份关闭仍显示最近记录但不承诺新备份', async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      enabled: false,
      frequency: 'manual',
      scheduled: {
        state: 'success',
        observed_at: '2026-12-14T02:00:00Z',
        completed_at: '2026-12-14T01:59:00Z',
        last_success_at: '2026-12-14T01:59:00Z',
      },
    })
    render(<App />)
    await screen.findByText(/定时备份结果/)
    expect(document.querySelector('.backup-scheduled p')!.textContent).toContain('最近一次：成功')
    expect(screen.getByText(/自动备份当前关闭/)).toBeInTheDocument()
  })
})

describe('个人盘和实验文件', () => {
  it('只显示当前绑定的实验目录与公共挂载，日备和额外备份设置互相独立', async () => {
    const now = new Date().toISOString()
    state.api.getStorageAccess = vi.fn(async () => ({
      exchange_bytes: 10 * 1024 ** 3,
      datasets: true,
      models: false,
    }))
    state.api.getMyHomeBackupSettings.mockResolvedValue({
      ...settings,
      enabled: false,
      frequency: 'manual',
      last_confirmed_success_at: now,
      scheduled: { state: 'success', platform_daily: true, observed_at: now, last_success_at: now },
    })
    render(<App />)
    const link = await screen.findByRole('link', { name: '打开我的实验文件' })
    expect(screen.getByRole('link', { name: /我的实验文件.*Nextcloud/ })).toHaveAttribute(
      'href',
      link.getAttribute('href'),
    )
    expect(state.api.getStorageAccess).toHaveBeenCalledTimes(1)
    const route = new URL(link.getAttribute('href')!)
    expect(route.pathname).toBe('/apps/user_oidc/login/1')
    const target = new URL(route.searchParams.get('redirectUrl')!, route.origin)
    expect(target.origin).toBe(route.origin)
    expect(target.pathname).toBe('/apps/files/files')
    expect(target.searchParams.get('dir')).toBe('/我的实验文件')
    for (const name of ['我的项目', '训练结果']) {
      const folder = screen.getByRole('link', { name: '在网盘打开' + name })
      const entry = new URL(folder.getAttribute('href')!)
      expect(entry.origin + entry.pathname).toBe(route.origin + route.pathname)
      const files = new URL(entry.searchParams.get('redirectUrl')!, entry.origin)
      expect(files.searchParams.get('dir')).toBe('/' + name)
      expect(folder).toHaveAttribute('rel', 'noopener noreferrer')
    }
    expect(screen.getByText('/exchange')).toBeInTheDocument()
    expect(screen.getByText('/datasets')).toBeInTheDocument()
    expect(screen.queryByText('/models')).toBeNull()
    expect(await screen.findByText('平台每日备份 · NAS')).toBeInTheDocument()
    expect(screen.queryByText(/自动备份当前关闭/)).toBeNull()
    fireEvent.click(screen.getByText('额外备份设置'))
    fireEvent.change(screen.getByLabelText('备份频率'), { target: { value: 'weekly' } })
    expect(state.api.updateMyHomeBackupSettings).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '保存备份设置' }))
    await waitFor(() =>
      expect(state.api.updateMyHomeBackupSettings).toHaveBeenCalledWith(
        { frequency: 'weekly', enabled: true },
        expect.any(String),
      ),
    )
  })
  it('撤权后刷新立即清除路径和直达入口，不会因为公共库能在 Cloud 打开而显示挂载', async () => {
    state.api.getStorageAccess = vi
      .fn()
      .mockResolvedValueOnce({ exchange_bytes: 10 * 1024 ** 3, datasets: true, models: true })
      .mockResolvedValue({ exchange_bytes: 0, datasets: false, models: false })
    render(<App />)
    expect(await screen.findByText('/exchange')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '刷新' }))
    await waitFor(() => expect(screen.queryByText('/exchange')).toBeNull())
    expect(screen.queryByText('打开我的实验文件')).toBeNull()
    expect(screen.queryByRole('link', { name: /在网盘打开/ })).toBeNull()
    expect(screen.queryByRole('link', { name: /我的实验文件.*Nextcloud/ })).toBeNull()
    expect(screen.queryByText('/datasets')).toBeNull()
    expect(screen.queryByText('/models')).toBeNull()
    expect(state.api.requestMyHomeBackup).not.toHaveBeenCalled()
  })
})
