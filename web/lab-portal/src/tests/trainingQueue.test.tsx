import { job, go, state, task } from './trainingSession'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { TrainingJob } from '../api/training'
import App from '../App'
import { TrainingQueue } from '../components/TrainingQueue'
import { elapsed } from '../components/TrainingStatus'

const queued: TrainingJob = {
  ...job,
  status: 'queued',
  reason: 'waiting_for_gpu',
  spec: { ...job.spec, node_count: 2, gpu_count: 4, launcher: 'torchrun', cpu: 4, memory_gib: 8 },
  created_at: '2027-01-01T13:10:00Z',
  queued_at: '2027-01-01T13:13:00Z',
  queue_expires_at: '2027-01-02T13:10:00Z',
  approval_expires_at: '2027-01-01T14:10:00Z',
  queue_shortfall: { cards: 1, cpu: 1, memory_gib: 2 },
  log_tail: '',
}

describe('训练排队详情', () => {
  it('区分排队上限和单次授权到期，取消后移除缺口', async () => {
    go('/' + task)
    state.api.getTrainingJob.mockResolvedValue(queued)
    render(<App />)
    expect(await screen.findByText('两台机器各需 2 张卡，还缺 1 张显卡、1 核 CPU、2 GiB 内存。')).toBeVisible()
    expect(screen.getByText('排队截止').nextElementSibling).toHaveTextContent('2027/01/02 21:10')
    expect(screen.getByText('单次授权到期').nextElementSibling).toHaveTextContent('2027/01/01 22:10')
    expect(screen.queryByText('运行日志')).toBeNull()
    expect(screen.queryByText('最晚结束')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '取消任务' }))
    fireEvent.click(screen.getByRole('button', { name: '确认取消' }))
    expect(await screen.findByText('正在收尾')).toBeVisible()
    expect(screen.queryByLabelText('排队信息')).toBeNull()
  })

  it('同机多卡只显示当前缺少的维度', () => {
    const spec: TrainingJob['spec'] = { ...queued.spec, gpu_count: 2, node_count: 1 }
    const row = { ...queued, spec, reason: 'waiting_for_node', queue_shortfall: { cards: 1, cpu: 0, memory_gib: 0 } }
    render(<TrainingQueue job={row} stale={false} />)
    expect(screen.getByText('需要同机 2 张卡，还缺 1 张显卡。')).toBeVisible()
  })

  it.each([
    [true, 'waiting_for_gpu', queued.queue_shortfall],
    [false, 'waiting_for_inventory', queued.queue_shortfall],
    [false, 'waiting_for_gpu', { cards: 5, cpu: 0, memory_gib: 0 }],
    [false, 'waiting_for_gpu', { cards: 0, cpu: -1, memory_gib: 0 }],
    [false, 'waiting_for_gpu', undefined],
  ] as const)('没有可信余量时保留截止时间，隐藏缺口 %s %s %o', (stale, reason, gap) => {
    render(<TrainingQueue job={{ ...queued, reason, queue_shortfall: gap }} stale={stale} />)
    expect(screen.queryByText(/还缺/)).toBeNull()
    expect(screen.getByText('排队截止')).toBeVisible()
  })

  it('几个小时的等待仍可直接读懂', () => {
    expect(elapsed(queued.queued_at!, queued.queue_expires_at)).toBe('23 小时 57 分')
  })
})
