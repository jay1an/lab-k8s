import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { TrainingOption } from '../api/training'
import { hardwareSelection, availability } from '../lib/trainingHardware'
import { distributedCommand, draftFor, initialDraft, prefilled, showCommand, trainingSpec } from '../lib/trainingInput'
import { trainingRequest } from '../lib/trainingCapacity'
import meBasic from '../fixtures/me/me-basic.json'
import { ddp as sample } from '../examples'

const t4: TrainingOption = {
  gpu_type_id: 'tesla-t4-16gb', gpu_tier: 'standard', environment: 'pytorch-2.7.1-cu128',
  product: 'Tesla T4', nominal_memory_gib: 16, visible_memory_mib: 15360, max_cards: 2,
  python: '3.13.18', pytorch: '2.7.1+cu128', cuda: '12.8', cudnn: '9.7.1',
  compute_capability: '7.5', image_digest: 'sha256:' + 'a'.repeat(64),
  total: 4, available: 4, max_free_on_node: 2,
}
const api = vi.hoisted(() => ({} as Record<string, ReturnType<typeof vi.fn>>))
vi.mock('../api', async () => ({
  ...await vi.importActual<typeof import('../api')>('../api'),
  createPortalApi: async () => api, readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
}))

const caps = { enabled: true, gpu_count: 1, gpu_type: t4.gpu_type_id, max_active: 1, max_minutes: 1440,
  profiles: [t4], launchers: ['python','torchrun'] as ('python'|'torchrun')[] }
const empty = async () => ({items: []})
function account(base: number) {
  const { limits, effective } = meBasic.usage
  return { ...meBasic, grants: [], csrf_token: 'fixture',
    usage: { ...meBasic.usage, limits: { ...limits, gpu_standard: base }, effective: { ...effective, gpu_standard: base } } }
}
function open(path = '/training/new') {
  window.history.replaceState({}, '', '/lab' + path)
  return render(<App />)
}
beforeEach(() => {
  Object.assign(api, {
    getMe: vi.fn(async () => account(2)), setCsrfToken: vi.fn(), trainingCapabilities: vi.fn(async () => caps),
    listTrainingJobs: vi.fn(empty), submitTraining: vi.fn(async () => { throw Error('offline') }),
    getTrainingJob: vi.fn(), cancelTraining: vi.fn(), listMyRequests: vi.fn(empty),
    createRequest: vi.fn(async ({ gpu_count }) => ({
      id: 'r1', pool: 'gpu-standard', status: 'PENDING', subject_id: meBasic.subject.coder_user_id,
      spec: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: gpu_count, gpu_premium: 0 },
      gpu_scope: 'tier_extra', duration_seconds: 7200, created_at: new Date().toISOString(), reason: '并行计算',
    })),
    listGPUTypes: vi.fn(empty),
  })
})
afterEach(cleanup)

describe('single-node training', () => {
  it('does not combine hosts, memory, tiers or unverified models', () => {
    const split = { ...t4, available: 2, max_free_on_node: 1 }
    expect(availability([split], 2)).toContain('等待同机')
    expect(availability([{ ...split, max_free_on_node: null }], 2)).toContain('待更新')
    const larger = { ...t4, gpu_type_id: 'future-test', product: 'Synthetic', visible_memory_mib: 24 * 1024 }
    const other = { ...larger, gpu_type_id: 'premium-test', gpu_tier: 'premium' as const }
    const configs = { ...caps, profiles: [t4, larger, other] }
    const draft = { gpu_count: 2, min_gpu_memory_gib: 16, launcher: 'torchrun' as const }
    expect(hardwareSelection(configs, draft).compatible).toEqual([larger])
    expect(hardwareSelection(configs, { ...draft, gpu_type_id: t4.gpu_type_id }).compatible).toEqual([])
    expect(hardwareSelection(configs, { ...draft, gpu_tier: 'premium' }).compatible).toEqual([other])
    expect(hardwareSelection(caps, { gpu_type_id: 'future-test' }).issue).toBeTruthy()
    expect(hardwareSelection({}, draft).issue).toBeTruthy()
    expect(hardwareSelection(caps, { gpu_count: 2 }).issue).toContain('启动方式')
  })
  it('round-trips hardware preferences without accepting a host or image', () => {
    const spec = trainingSpec({ ...initialDraft, project: 'train', gpu_count: 2, gpu_type_id: t4.gpu_type_id,
      launcher: 'torchrun', environment: t4.environment, command: 'python train.py --size 12' }, 'student')
    expect(showCommand(spec)).toBe('torchrun --nproc-per-node=2 train.py --size 12')
    const encode = (x: unknown) => '#train=' + btoa(JSON.stringify(x))
    const draft = prefilled(encode({ ...spec, node: 'fake', image: 'fake' }), 'student')
    expect(trainingSpec(draft, 'student')).toEqual(spec)
    expect(trainingSpec(draftFor(spec), 'student')).toEqual(spec)
    for (const override of [{ gpu_count: 1 }, { gpu_count: 0 }, { gpu_count: 9 }, { gpu_type_id: 2 },
      { min_gpu_memory_gib: -2 }, { launcher: 'other' }, { environment: '/path' }]) {
      expect(() => prefilled(encode({ ...spec, ...override }), 'student')).toThrow()
    }
  })
  it('matches the selected CPU and RAM on a single eligible host before submission', () => {
    const profile = { ...t4, slots: [{ cards: 1, cpu: 4, memory_gib: 7 }, { cards: 2, cpu: 3, memory_gib: 8 }] }
    const check = (cards: number, cpu: number, memory: number) => hardwareSelection({ ...caps, profiles: [profile] },
      { cpu, memory_gib: memory, gpu_count: cards }).capacity
    expect(check(1, 4, 7).ready).toBe(true)
    expect(check(1, 4, 8)).toEqual({ ready: false, text: '有空卡，需等同机 CPU 和内存' })
    expect(check(2, 4, 7).text).toBe('有空卡，需等同机 CPU')
    expect(check(1, 3, 10).text).toBe('有空卡，需等同机内存')
    expect(check(2, 3, 8).ready).toBe(true)
  })

  it('previews the built-in recipe without submitting or carrying paths from a student project', async () => {
    api.trainingCapabilities.mockResolvedValue({ ...caps, examples: ['linear'] })
    open()
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: 'projects/我的模型' } })
    fireEvent.change(screen.getByLabelText('运行命令'), { target: { value: 'my.py --resume' } })
    fireEvent.click(screen.getByRole('button', { name: '试用示例' }))
    expect(screen.getByText('用 PyTorch 拟合一条直线')).toBeVisible()
    expect(screen.queryByLabelText('项目目录')).toBeNull()
    expect(api.submitTraining).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '双卡 DDP' }))
    expect(screen.getByRole('link', { name: '下载代码' })).toHaveAttribute('download', 'train_ddp.py')
    const button = screen.getByRole('button', { name: '提交示例任务' })
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(button)
    await waitFor(() => expect(api.submitTraining).toHaveBeenCalledTimes(1))
    const spec = api.submitTraining.mock.calls[0][0]
    expect(spec).toEqual({ project_source: 'example', project: 'linear', script: 'train_ddp.py',
      launcher: 'torchrun', cpu: 1, memory_gib: 2, minutes: 5, gpu_count: 2,
      environment: t4.environment, gpu_tier: 'standard', args: [] })
    expect(draftFor(spec)).toMatchObject({ example: 2, project: '' })
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: '返回我的项目' }))
    expect(screen.getByLabelText('项目目录')).toHaveValue('projects/我的模型')
    expect(screen.getByLabelText('运行命令')).toHaveValue('my.py --resume')
  })

  it('keeps a one-card allowance and explicit submit when following a sample link', async () => {
    api.trainingCapabilities.mockResolvedValue({ ...caps, examples: ['linear'] })
    api.getMe.mockResolvedValue(account(1))
    open('/training/new?example=linear')
    const submit = await screen.findByRole('button', { name: '提交示例任务' })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: '双卡 DDP' }))
    expect(screen.getByRole('link', { name: '申请 2 张 GPU' })).toBeVisible()
    expect(api.submitTraining).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '单卡' }))
    fireEvent.click(screen.getByRole('button', { name: '提交示例任务' }))
    await waitFor(() => expect(api.submitTraining).toHaveBeenCalledTimes(1))
    expect(api.submitTraining.mock.calls[0][0]).toMatchObject({ project_source: 'example', gpu_count: 1,
      launcher: 'python', script: 'train.py', minutes: 5 })
  })

  it('requires an explicit multi-card launcher, then submits one job and drops DDP on single', async () => {
    open()
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: 'ddp' } })
    fireEvent.change(screen.getByLabelText('显卡型号'), { target: { value: t4.gpu_type_id } })
    fireEvent.click(screen.getByRole('button', { name: '2 张' }))
    expect(screen.getByText('同机可用 2 张')).toBeVisible()
    const submit = screen.getByRole('button', { name: '提交任务' })
    fireEvent.click(submit)
    await screen.findByText('请选择多卡启动方式。')
    expect(api.submitTraining).not.toHaveBeenCalled()
    const link = screen.getByRole('link', { name: '下载双卡示例' })
    expect(link).toHaveAttribute('download', 'train_ddp.py')
    expect(decodeURIComponent(link.getAttribute('href')!.split(',')[1])).toBe(sample)
    fireEvent.change(screen.getByLabelText('多卡启动方式'), { target: { value: 'torchrun' } })
    fireEvent.click(submit)
    await waitFor(() => expect(api.submitTraining).toHaveBeenCalledTimes(1))
    expect(api.submitTraining.mock.calls[0][0]).toMatchObject({ project: 'ddp', gpu_count: 2, launcher: 'torchrun',
      gpu_type_id: t4.gpu_type_id, gpu_tier: 'standard', environment: t4.environment })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: '1 张' }))
    expect(screen.queryByLabelText('多卡启动方式')).toBeNull()
    fireEvent.click(submit)
    await waitFor(() => expect(api.submitTraining).toHaveBeenCalledTimes(2))
    expect(api.submitTraining.mock.calls[1][0]).toMatchObject({ gpu_count: 1, launcher: 'python' })
  })
  it('accepts the copied DDP command as structured fields, never forwarding launcher options', async () => {
    const command = showCommand({script: 'my train.py', args: ['--rate', '0.05'], launcher: 'torchrun', gpu_count: 2})
    for (const input of ['torchrun --nnodes=2 train.py', 'torchrun --nproc-per-node=2 --nnodes=2 train.py',
      'torchrun --nproc-per-node=2 python train.py', 'torchrun --nproc-per-node=2 ../train.py']) {
      expect(distributedCommand(input)).toBeUndefined()
    }
    open()
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: 'demo' } })
    const field = screen.getByLabelText('运行命令')
    fireEvent.change(field, { target: { value: command } })
    expect(field).toHaveValue('"my train.py" --rate 0.05')
    expect(screen.getByLabelText('多卡启动方式')).toHaveValue('torchrun')
    expect(screen.getByRole('button', { name: '2 张' })).toHaveAttribute('aria-pressed', 'true')
    expect(api.submitTraining).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '提交任务' }))
    await waitFor(() => expect(api.submitTraining).toHaveBeenCalledTimes(1))
    expect(api.submitTraining.mock.calls[0][0]).toMatchObject({ gpu_count: 2, launcher: 'torchrun',
      script: 'my train.py', args: ['--rate', '0.05'] })
  })
  it('does not request a grant when the pasted launcher would require another host', async () => {
    api.getMe.mockResolvedValue(account(0))
    open()
    const field = await screen.findByLabelText('运行命令')
    fireEvent.change(field, { target: { value: 'torchrun --nproc-per-node=4 train.py' } })
    expect(screen.getByText(/没有匹配的单机配置/)).toBeVisible()
    expect(screen.queryByRole('link', { name: /申请额外/ })).toBeNull()
    expect(screen.getByRole('button', { name: '提交任务' })).toBeDisabled()
    expect(api.createRequest).not.toHaveBeenCalled()
  })
  it('单次训练按总数申请，精确到分钟', async () => {
    api.getMe.mockResolvedValue(account(0))
    open(trainingRequest(125, 2))
    expect(await screen.findByText('本次训练共 2 张 GPU · 2 小时 5 分钟')).toBeInTheDocument()
    expect(screen.queryByText(/额外 2 张/)).toBeNull()
  })
  it.each([0, 1])('requests one two-card run without stacking %i base cards', async base => {
    api.getMe.mockResolvedValue(account(base))
    open()
    fireEvent.click(await screen.findByRole('button', { name: '2 张' }))
    const path = trainingRequest(60, 2)
    expect(screen.getByRole('link', { name: '申请 2 张 GPU' })).toHaveAttribute('href', '/lab' + path)
    cleanup()
    open(path)
    const send = await screen.findByRole('button', { name: '提交申请' })
    fireEvent.change(screen.getByLabelText(/申请用途/), { target: { value: '并行计算' } })
    fireEvent.click(send)
    expect(await screen.findByRole('link', { name: '查看申请' })).toHaveAttribute('href', '/lab/requests/r1')
    await waitFor(() => expect(api.createRequest).toHaveBeenCalledWith(expect.objectContaining({
      pool: 'gpu-standard', gpu_count: 2, gpu_scope: 'training',
    }), expect.any(String)))
  })
})
