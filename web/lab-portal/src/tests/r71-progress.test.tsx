import { StrictMode } from 'react'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/transport'
import type { TrainingJob } from '../api/training'
import { TrainingProgress, useTrackJob } from '../portal/TrainingProgress'
import { TaskActivity, TaskBell, TaskFinished } from '../components/TaskAlerts'

const api = vi.hoisted(() => ({ listTrainingJobs: vi.fn(), getTrainingJob: vi.fn() }))
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => ({ api }) }))

const active: TrainingJob = {
  id: '11111111-1111-4111-8111-111111111111', status: 'running', output: 'LabRuns/one',
  spec: { project: 'private-name', script: 'train.py', args: ['no-notification'], cpu: 1, memory_gib: 2, minutes: 15 },
  created_at: '2026-12-22T03:00:00Z', updated_at: '2026-12-22T03:45:00Z',
}
const completed: TrainingJob = { ...active, status: 'succeeded', updated_at: '2026-12-22T03:46:00Z', log_tail: 'logs hidden' }
const requestPermission = vi.fn()
const show = vi.fn(), close = vi.fn()

function Content({ job }: { job?: TrainingJob }) {
  useTrackJob(job)
  return <><TaskActivity /><TaskBell id={active.id} /><TaskFinished /></>
}

function view(job?: TrainingJob, key = 'student', path = '/workspaces') {
  return <StrictMode><MemoryRouter initialEntries={[path]}>
    <TrainingProgress enabled key={key}><Content job={job} /></TrainingProgress>
  </MemoryRouter></StrictMode>
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('Notification', class {
    static requestPermission = requestPermission
    static permission = 'default'
    close = close
    constructor(title: string) { show(title) }
  })
  requestPermission.mockImplementation(async () => {
    Object.assign(Notification, { permission: 'granted' })
    return 'granted'
  })
  api.listTrainingJobs.mockResolvedValue({ items: [completed] })
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

describe('本次 GPU 任务进度', () => {
  it('survives navigation, shows one result link, stops polling, and rejects a stale status', async () => {
    const root = render(view(active))
    expect(screen.getByText('运行中')).toBeVisible()
    root.rerender(view())
    await act(() => vi.advanceTimersByTimeAsync(12_001))
    expect(screen.getByRole('link', { name: '查看结果' })).toHaveAttribute('href', '/training/' + active.id)
    fireEvent.click(screen.getByRole('button', { name: '关闭任务提醒' }))
    root.rerender(view(active))
    await act(() => vi.advanceTimersByTimeAsync(60_000))
    expect(screen.queryByText('运行中')).toBeNull()
    expect(screen.queryByText('查看结果')).toBeNull()
    expect(api.listTrainingJobs).toHaveBeenCalledTimes(1)
    expect(requestPermission).not.toHaveBeenCalled()
    expect(show).not.toHaveBeenCalled()
  })
  it('does not announce historical jobs or share a watch across accounts', async () => {
    const root = render(view(completed))
    expect(screen.queryByText('查看结果')).toBeNull()
    root.rerender(view(active, 'other'))
    root.rerender(view(undefined, 'new'))
    await act(() => vi.advanceTimersByTimeAsync(30_000))
    expect(screen.queryByText('运行中')).toBeNull()
    expect(api.listTrainingJobs).not.toHaveBeenCalled()
    expect(show).not.toHaveBeenCalled()
  })
  it('reuses the task page poll and notifies only after a click without showing a file or argument', async () => {
    const detail = '/training/' + active.id
    const root = render(view(active, 'owner', detail))
    await act(() => vi.advanceTimersByTimeAsync(30_000))
    expect(api.listTrainingJobs).not.toHaveBeenCalled()
    await act(async () => { fireEvent.click(screen.getByText('结束时提醒我')) })
    expect(requestPermission).toHaveBeenCalledTimes(1)
    expect(screen.getByText('已开提醒')).toBeVisible()
    root.rerender(view(completed, 'owner', detail))
    expect(show).toHaveBeenCalledExactlyOnceWith('GPU 任务已完成')
    expect(screen.queryByText('查看结果')).toBeNull()
    root.unmount()
    expect(close).toHaveBeenCalledTimes(1)
  })
  it('clears both progress and notification intent after revocation, and stops background reads', async () => {
    api.listTrainingJobs.mockRejectedValueOnce(new ApiError({status:403,code:'ACCESS_DENIED',message:'denied'}))
    const root = render(view(active))
    await act(async () => { fireEvent.click(screen.getByText('结束时提醒我')) })
    root.rerender(view())
    await act(() => vi.advanceTimersByTimeAsync(12_001))
    expect(screen.queryByText('运行中')).toBeNull()
    expect(screen.queryByText('已开提醒')).toBeNull()
    await act(() => vi.advanceTimersByTimeAsync(36_000))
    expect(api.listTrainingJobs).toHaveBeenCalledTimes(1)
    root.rerender(view(completed))
    expect(show).not.toHaveBeenCalled()
  })
  it('keeps the in-page notice when desktop notifications are denied', async () => {
    requestPermission.mockResolvedValueOnce('denied')
    const root = render(view(active))
    await act(async () => { fireEvent.click(screen.getByText('结束时提醒我')) })
    expect(screen.getByText(/未允许通知/)).toBeVisible()
    root.rerender(view({ ...completed, status: 'timed_out' }))
    expect(screen.getByText('GPU 任务已超时')).toBeVisible()
    expect(show).not.toHaveBeenCalled()
  })
})
