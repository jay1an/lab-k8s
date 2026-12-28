import { go, state, task, job } from './trainingSession'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { ApiError } from '../api/client'
import { refreshPortalData } from '../lib/refresh'
import App from '../App'

async function openDialog() {
  go('/' + task)
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: '取消任务' }))
}

function submit() {
  fireEvent.click(screen.getByRole('button', { name: '确认取消' }))
}

describe('取消 GPU 任务', () => {
  it('先确认，再发送请求', async () => {
    await openDialog()
    expect(state.api.cancelTraining).not.toHaveBeenCalled()
    submit()
    await waitFor(() => expect(state.api.cancelTraining).toHaveBeenCalledWith(task, expect.any(String)))
  })

  it('取消已受理时，刷新返回旧记录也不能再次取消', async () => {
    await openDialog()
    submit()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByRole('button', { name: '取消任务' })).toBeDisabled()
    expect(screen.getAllByText('正在收尾').length).toBeGreaterThan(0)
    state.api.getTrainingJob.mockResolvedValue({ ...job, status: 'cancelled', reason: 'user_cancelled' })
    act(refreshPortalData)
    expect(await screen.findByRole('link', { name: '再次运行' })).toBeVisible()
    expect(state.api.cancelTraining).toHaveBeenCalledOnce()
  })

  it('其他页面已请求取消时关闭确认框', async () => {
    await openDialog()
    state.api.getTrainingJob.mockResolvedValue({ ...job, status: 'stopping', reason: 'user_cancelled' })
    act(refreshPortalData)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByRole('button', { name: '取消任务' })).toBeDisabled()
    expect(state.api.cancelTraining).not.toHaveBeenCalled()
  })

  it('取消请求丢失回执时先复查，仍能取消则重用同一请求编号', async () => {
    state.api.cancelTraining.mockRejectedValueOnce(
      new ApiError({ status: 503, code: 'UNAVAILABLE', message: 'unavailable' }),
    )
    await openDialog()
    const checks = state.api.getTrainingJob.mock.calls.length
    submit()
    await waitFor(() => expect(state.api.getTrainingJob.mock.calls.length).toBeGreaterThan(checks))
    await waitFor(() => expect(screen.getByRole('button', { name: '确认取消' })).toBeEnabled())
    submit()
    await waitFor(() => expect(state.api.cancelTraining).toHaveBeenCalledTimes(2))
    const [first, retry] = state.api.cancelTraining.mock.calls
    expect(first[1]).toBeTruthy()
    expect(retry).toEqual(first)
  })

  it('确认取消时已失去权限，移除日志、按钮和进度', async () => {
    state.api.cancelTraining.mockRejectedValue(
      new ApiError({ status: 403, code: 'ACCESS_DENIED', message: 'denied' }),
    )
    await openDialog()
    submit()
    await screen.findByRole('link', { name: '返回 GPU 任务' })
    expect(screen.queryByRole('button', { name: '取消任务' })).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.title).not.toMatch(/运行中/)
    expect(document.body).not.toHaveTextContent('loss=0.1')
  })

  it('收到其他页面的取消结果后，较早的刷新结果不能恢复取消操作', async () => {
    await openDialog()
    state.api.getTrainingJob.mockResolvedValueOnce({ ...job, status: 'stopping', reason: 'user_cancelled' })
    act(refreshPortalData)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    const checks = state.api.getTrainingJob.mock.calls.length
    act(refreshPortalData)
    await waitFor(() => expect(state.api.getTrainingJob.mock.calls.length).toBeGreaterThan(checks))
    expect(screen.getByRole('button', { name: '取消任务' })).toBeDisabled()
    expect(screen.getAllByText('正在收尾').length).toBeGreaterThan(0)
    expect(screen.queryByText('运行中')).toBeNull()
  })

  it('回执丢失但复查已开始收尾，显示受理进度，避免误报已取消', async () => {
    await openDialog()
    state.api.cancelTraining.mockRejectedValueOnce(new Error('network error'))
    state.api.getTrainingJob.mockResolvedValue({ ...job, status: 'stopping', reason: 'user_cancelled' })
    submit()
    expect(await screen.findByText('已收到取消请求，正在释放资源。')).toBeVisible()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.queryByText('你取消了这次任务。')).toBeNull()
    expect(state.api.cancelTraining).toHaveBeenCalledOnce()
  })

  it('确认前任务已成功，保留完成状态和输出入口', async () => {
    await openDialog()
    state.api.cancelTraining.mockResolvedValueOnce({ ...job, status: 'succeeded' })
    submit()
    expect(await screen.findByRole('link', { name: '再次运行' })).toBeVisible()
    expect(screen.getAllByText('已完成').length).toBeGreaterThan(0)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.queryByText('你取消了这次任务。')).toBeNull()
  })

  it.each([{ id: 'other', status: 'cancelled' }, { status: 'running' }, { status: 'unknown' }])(
    '无法核对回执 %o 时，不视为取消成功',
    async (fields) => {
      await openDialog()
      const checks = state.api.getTrainingJob.mock.calls.length
      state.api.cancelTraining.mockResolvedValueOnce({ ...job, ...fields, log_tail: 'other-task' })
      submit()
      await waitFor(() => expect(state.api.getTrainingJob.mock.calls.length).toBeGreaterThan(checks))
      expect(screen.getByRole('dialog')).toBeVisible()
      expect(document.body).not.toHaveTextContent('other-task')
      expect(state.api.cancelTraining).toHaveBeenCalledOnce()
    },
  )
})
