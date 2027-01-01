import { state, task, spec, job, caps, go } from './trainingSession'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { ApiError } from '../api/transport'
import type { TrainingJob } from '../api/training'
import { continuationDraft, continueSpec, canContinue } from '../lib/trainingResume'
import { draftFor, trainingSpec } from '../lib/trainingInput'
import cases from '../../../../services/training-hardware/resume/testdata/selection.json'
import App from '../App'

const now = new Date().toISOString()
const gpu = {
  gpu_type_id: 'test-gpu', gpu_tier: 'standard' as const, environment: 'test-env', product: 'GPU model',
  nominal_memory_gib: 16, visible_memory_mib: 15360, max_cards: 2, total: 4, available: 4,
  python: '3.13.1', pytorch: '2.7.1+cu128', cuda: '12.8', cudnn: '9.7.1',
  compute_capability: '7.5', image_digest: 'sha256:' + 'a'.repeat(64),
}
const node = { node: 'node-a', observed_at: now, confirmed: true }
const source: TrainingJob = {
  ...job, status: 'cancelled', can_resume: true, started_at: now, finished_at: now,
  placement: { ...gpu, ...node, driver: '580.178.04', driver_cuda: '13.0' },
  spec: { ...spec, training_grant_id: 'expired-grant', gpu_count: 1, launcher: 'python' },
}

function visit(path = '/new?resume=' + task, enabled = true, previous = source) {
  go(path)
  state.api.trainingCapabilities.mockResolvedValue({ ...caps, resume: enabled, profiles: [gpu], launchers: ['python'] })
  state.api.getTrainingJob.mockResolvedValue(previous)
  state.api.listTrainingJobs.mockResolvedValue({ items: [previous] })
  render(<App />)
}

describe('从已结束的任务续训', () => {
  it('保留历史命令、数据与双机布局，锁定实际使用的显卡，去除原有单次授权', () => {
    const previous = {
      ...source, placement: { ...source.placement!, peer: { ...node, node: 'node-b' } },
      spec: { ...source.spec, gpu_count: 4, launcher: 'torchrun' as const, node_count: 2 as const,
        cpu: 4, memory_gib: 12, input_source: 'datasets' as const, input: '训练集 A',
        resume: { job_id: 'older', argument: 'env' as const, path: 'outputs/last.pt' } },
    }
    const draft = continuationDraft(previous)
    const request = continueSpec(previous, { ...draft, minutes: 10, command: 'ignored.py', gpu_count: 1 })
    expect(request).toMatchObject({ gpu_count: 4, node_count: 2, launcher: 'torchrun', minutes: 10,
      gpu_type_id: gpu.gpu_type_id, environment: gpu.environment, input: '训练集 A', input_source: 'datasets',
      script: spec.script, args: spec.args })
    expect(request.resume).toEqual({ job_id: source.id, argument: 'env' })
    expect(request.training_grant_id).toBeUndefined()
    expect(trainingSpec(draftFor(request), 'qa').resume).toBeUndefined()
  })

  it('已停用、收尾中、来源未核实、路径错误或原命令已有断点时不能续训', () => {
    expect(canContinue({ ...source, status: 'stopping' })).toBe(false)
    expect(canContinue({ ...source, can_resume: undefined })).toBe(false)
    expect(canContinue({ ...source, placement: undefined })).toBe(false)
    const draft = continuationDraft(source)
    for (const path of ['..', '../../last.pt', 'outputs/half.pt.part', 'checkpoint-x', '/input/a.bin', 'secret.pt', '']) {
      expect(() => continueSpec(source, { ...draft, checkpoint: { argument: '--resume', path } })).toThrow()
    }
    expect(() => continueSpec({ ...source, spec: { ...spec, args: ['--resume=old'] } }, draft)).toThrow()
  })

  it.each(cases)('识别完整断点与单独组件 $path', ({ path, component }) => {
    const draft = continuationDraft(source)
    const submit = () => continueSpec(source, { ...draft, checkpoint: { argument: '--resume', path } })
    if (component) expect(submit).toThrow(/完整/)
    else expect(submit().resume?.path).toBe(path)
  })

  it('发现单独分片时阻止提交，一次点击改用已识别的目录', async () => {
    visit()
    fireEvent.click(await screen.findByRole('button', { name: '指定路径' }))
    const input = screen.getByLabelText('断点路径')
    const button = screen.getByRole('button', { name: '提交续训任务' })
    fireEvent.change(input, { target: { value: 'model-00001-of-00002.safetensors' } })
    expect(button).toBeDisabled()
    expect(screen.queryByRole('button', { name: '使用完整目录' })).toBeNull()
    fireEvent.change(input, { target: { value: 'outputs/checkpoint-19/model-00001-of-00002.safetensors' } })
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(button).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: '使用完整目录' }))
    expect(input).toHaveValue('outputs/checkpoint-19')
    await waitFor(() => expect(button).toBeEnabled())
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })

  it.each(['prepared', 'possible'] as const)('准备阶段留有文件可整理，不能续训或冒充训练结果 %s', async file_state => {
    const history = { ...source, started_at: undefined, status: 'cancelled' as const, file_state }
    expect(canContinue(history)).toBe(false)
    visit('/' + task, true, history)
    fireEvent.click(await screen.findByRole('button', { name: '整理文件' }))
    expect(screen.getByText('~/LabRuns/' + task + '/')).toBeVisible()
    expect(screen.getByText('复制查看命令')).toBeVisible()
    expect(screen.queryByText('在网盘查看结果')).toBeNull()
    expect(screen.queryByText('继续训练')).toBeNull()
  })

  it('原任务仍被使用时不显示清理入口，并且不会误标自定义的启动器', async () => {
    const parent: TrainingJob = { ...source, file_state: 'in_use' as const, spec: { ...spec,
      launcher: 'torchrun' as const, gpu_count: 4, node_count: 2, script: 'train_fsdp.py' } }
    visit('/' + task, true, parent)
    expect(await screen.findByText(/续训正在使用这个目录/)).toBeVisible()
    expect(screen.queryByText('整理文件')).toBeNull()
    expect(screen.queryByText('继续训练')).toBeNull()
    expect(screen.getByText('torchrun')).toBeVisible()
    expect(screen.queryByText(/DDP/)).toBeNull()
    expect(screen.getByRole('button', { name: '复制基础命令' })).toBeVisible()
  })

  it('续训的命令按钮标明只复制基础命令', async () => {
    visit('/' + task, true, { ...source, spec: { ...spec, resume: { job_id: task, argument: '--resume' } } })
    expect(await screen.findByRole('button', { name: '复制基础命令' })).toBeVisible()
    expect(screen.queryByRole('button', { name: '复制命令' })).toBeNull()
  })

  it('单卡示例只提供直接续训，原来的单次授权不会复用', async () => {
    const example: TrainingJob = {
      ...source, spec: { ...source.spec, project_source: 'example', project: 'linear', script: 'train.py',
        args: [], cpu: 1, memory_gib: 2, minutes: 5 },
    }
    const draft = continuationDraft(example)
    expect(draft.example).toBeUndefined()
    expect(continueSpec(example, draft)).toMatchObject({
      project_source: 'example', gpu_count: 1, minutes: 5, cpu: 1, memory_gib: 2,
      resume: { job_id: task, argument: '--resume' },
    })
    visit('/new?resume=' + task, true, example)
    expect(await screen.findByText('从上次保存的轮次继续')).toBeVisible()
    expect(screen.queryByRole('button', { name: '指定路径' })).toBeNull()
    expect(screen.queryByRole('button', { name: '试用示例' })).toBeNull()
  })

  it('保留参数结束符，分片示例与通用压缩包分开处理', () => {
    const original = { ...source, spec: { ...source.spec, args: ['--', '--literal'] } }
    const draft = continuationDraft(original)
    expect(draft.checkpoint?.argument).toBe('env')
    const checkpoint = { argument: 'env' as const, path: 'outputs/last.fsdp.zip' }
    expect(continueSpec(original, { ...draft, checkpoint }).resume?.path).toBe(checkpoint.path)
    expect(() => continueSpec(original, { ...draft, checkpoint: { ...checkpoint, path: 'anything.zip' } })).toThrow()
  })

  it('旧服务或混合链接不会回退成一次新训练', async () => {
    visit('/new?resume=' + task + '&from=' + task)
    expect(await screen.findByText('这次任务暂时无法续训')).toBeVisible()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })

  it('旧服务不显示续训入口', async () => {
    visit('/' + task, false)
    expect(await screen.findByRole('link', { name: '再次运行' })).toBeVisible()
    expect(screen.queryByRole('link', { name: '继续训练' })).toBeNull()
  })

  it('响应丢失后重试使用同一个请求编号，改选断点后使用新编号', async () => {
    state.api.submitTraining = vi.fn().mockRejectedValue(new ApiError({
      message: 'offline', code: 'NETWORK', status: 0,
    }))
    visit()
    const button = await screen.findByRole('button', { name: '提交续训任务' })
    async function submit(count: number) {
      await waitFor(() => expect(button).toBeEnabled())
      fireEvent.click(button)
      await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledTimes(count))
    }
    await submit(1)
    await submit(2)
    fireEvent.click(screen.getByRole('button', { name: '指定路径' }))
    fireEvent.change(screen.getByLabelText('断点路径'), { target: { value: 'outputs/last.ckpt' } })
    await submit(3)
    const [a, b, c] = state.api.submitTraining.mock.calls
    expect(a[0].resume).toEqual({ job_id: task, argument: '--resume' })
    expect(a[1]).toBeTruthy()
    expect(a).toEqual(b)
    expect(c[1]).not.toEqual(b[1])
    expect(c[0].resume.path).toBe('outputs/last.ckpt')
    expect(c[0].training_grant_id).toBeUndefined()
  })
})
