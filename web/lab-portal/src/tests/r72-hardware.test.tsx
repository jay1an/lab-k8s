import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { TrainingOption } from '../api/training'
import { refreshPortalData } from '../lib/refresh'
import { hardwareSelection, availability, pairBudget } from '../lib/trainingHardware'
import { distributedCommand, draftFor, initialDraft, prefilled, showCommand, trainingSpec } from '../lib/trainingInput'
import { cardChoices, cardLimit, requestedRun } from '../lib/trainingOffer'
import type { Me } from '../api/types'
import { approvedRun, trainingRequest } from '../lib/trainingCapacity'
import meBasic from '../fixtures/me/me-basic.json'
import { ddp as sample, fsdp } from '../examples'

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
  it('更新空闲卡数不影响确认，更换默认运行环境则要求重新确认', async () => {
    const person = account(0)
    api.getMe.mockResolvedValue({
      ...person, training_allowance: { standard_cards: 0, max_minutes: 0 },
      grants: [{
        id: crypto.randomUUID(), subject_id: person.subject.coder_user_id, state: 'ACTIVE', uses_consumed: 0,
        valid_from: new Date(Date.now() - 60_000).toISOString(), valid_until: new Date(Date.now() + 900_000).toISOString(),
        run_seconds: 7200, spec: {
          pool: 'gpu-standard', gpu_scope: 'training', max_uses: 1, max_concurrent: 1,
          max_spec: { gpu_standard: 1, gpu_premium: 0 },
        },
      }],
    })
    open()
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: 'projects/实验' } })
    const submit = await screen.findByRole('button', { name: '用单次授权提交' })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(submit)
    const confirm = screen.getByRole('button', { name: '确认提交' })
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('python train.py')
    expect(dialog).toHaveTextContent('PyTorch 2.7.1 · CUDA 12.8')
    const refresh = (changes: Partial<TrainingOption>) => {
      api.trainingCapabilities.mockResolvedValue({ ...caps, profiles: [{ ...t4, ...changes }] })
      refreshPortalData()
    }
    await act(async () => refresh({ available: 1, max_free_on_node: 1 }))
    expect(confirm).toBeInTheDocument()
    await act(async () => refresh({ environment: 'pytorch-next' }))
    expect(await screen.findByText('任务条件已变化，请返回后重新确认。')).toBeInTheDocument()
    expect(confirm).not.toBeInTheDocument()
    expect(api.submitTraining).not.toHaveBeenCalled()
  })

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

  async function editProject() {
    api.trainingCapabilities.mockResolvedValue({ ...caps, examples: ['linear'] })
    open()
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: 'course/模型' } })
    fireEvent.change(screen.getByLabelText('运行命令'), { target: { value: 'python train.py --fold 7' } })
    await waitFor(() => expect(screen.getByRole('button', { name: '提交任务' })).toBeEnabled())
  }

  function visit(path: string) {
    act(() => {
      history.pushState({ key: crypto.randomUUID() }, '', '/lab/training' + path)
      window.dispatchEvent(new PopStateEvent('popstate'))
    })
  }

  async function resumeOriginal() {
    fireEvent.click(await screen.findByRole('link', { name: '继续填写' }))
    expect(await screen.findByLabelText('项目目录')).toHaveValue('course/模型')
    expect(screen.getByLabelText('运行命令')).toHaveValue('python train.py --fold 7')
  }

  it('opens an explicit sample link over a personal draft and cancellation keeps the draft', async () => {
    await editProject()
    visit('/new?example=linear')
    fireEvent.click(await screen.findByRole('button', { name: '双卡 DDP' }))
    expect(screen.getByRole('link', { name: '下载代码' })).toHaveAttribute('download', 'train_ddp.py')
    fireEvent.click(screen.getByRole('button', { name: '取消' }))
    await resumeOriginal()
    expect(api.submitTraining).not.toHaveBeenCalled()
  })

  it('a completed sample submission never deletes an unrelated unsent project', async () => {
    const id = 'f0c9b897-5846-42d7-8a98-413cd234197c'
    const result = { id, status: 'succeeded', spec: { project_source: 'example', project: 'linear',
      script: 'train.py', args: [], cpu: 1, memory_gib: 2, minutes: 5, gpu_count: 1 },
      created_at: new Date().toISOString(), updated_at: new Date().toISOString(), output: 'LabRuns/' + id }
    api.submitTraining.mockResolvedValue(result)
    api.getTrainingJob.mockResolvedValue(result)
    await editProject()
    fireEvent.click(screen.getByRole('button', { name: '试用示例' }))
    fireEvent.click(screen.getByRole('button', { name: '提交示例任务' }))
    await screen.findByRole('link', { name: '再次运行' })
    visit('')
    await resumeOriginal()
    expect(api.submitTraining).toHaveBeenCalledOnce()
    expect(api.submitTraining.mock.calls[0][0].project_source).toBe('example')
  })

  it('retains independent retry keys when both project and example responses were lost', async () => {
    await editProject()
    async function trySubmit(example: boolean) {
      const name = example ? '提交示例任务' : '提交任务'
      const button = screen.getByRole('button', { name })
      await waitFor(() => expect(button).toBeEnabled())
      fireEvent.click(button)
      await waitFor(() => expect(button).toBeEnabled())
    }
    await trySubmit(false)
    fireEvent.click(screen.getByRole('button', { name: '试用示例' }))
    await trySubmit(true)
    fireEvent.click(screen.getByRole('button', { name: '返回我的项目' }))
    await trySubmit(false)
    fireEvent.click(screen.getByRole('button', { name: '试用示例' }))
    await trySubmit(true)
    const [first, example, retry, retryExample] = api.submitTraining.mock.calls
    expect(first[1]).not.toBe(example[1])
    expect(retry).toEqual(first)
    expect(retryExample).toEqual(example)
  })

  it('keeps a one-card allowance and explicit submit when following a sample link', async () => {
    api.trainingCapabilities.mockResolvedValue({ ...caps, examples: ['linear'] })
    api.getMe.mockResolvedValue(account(1))
    open('/training/new?example=linear')
    const submit = await screen.findByRole('button', { name: '提交示例任务' })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: '双卡 DDP' }))
    expect(await screen.findByRole('link', { name: '申请 2 张 GPU' })).toBeVisible()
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
    expect(await screen.findByRole('link', { name: '申请 GPU' })).toBeVisible()
    fireEvent.change(field, { target: { value: 'torchrun --nproc-per-node=4 train.py' } })
    expect(screen.getByText(/没有匹配的单机配置/)).toBeVisible()
    expect(screen.queryByRole('link', { name: /^申请.*GPU/ })).toBeNull()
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
    expect(await screen.findByRole('link', { name: '申请 2 张 GPU' })).toHaveAttribute('href', '/lab' + path)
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

describe('request to run', () => {
  const manual = '/requests/new?pool=gpu-standard&for=training'
  const edit = (label: string | RegExp, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } })

  it('switches between independent drafts, asking for the total even with one base card', async () => {
    api.getMe.mockResolvedValue({ ...account(1), training_allowance: {standard_cards:1, max_minutes:480} })
    api.trainingCapabilities.mockResolvedValue({...caps,profiles:[{...t4,max_free_on_node:0,available:0}]})
    open('/requests/new')
    const jobs = await screen.findByRole('button', { name: /GPU 任务.*单次训练/ })
    edit(/申请用途/, '交互调试')
    fireEvent.click(jobs)
    expect(await screen.findByText('已有匹配的训练额度')).toBeVisible()
    expect(screen.queryByRole('button', {name:'提交申请'})).toBeNull()
    fireEvent.click(screen.getByRole('button', {name:'增加一张'}))
    expect(screen.getByRole('button', {name:'增加一张'})).toBeDisabled()
    expect(screen.getByLabelText(/申请用途/)).toHaveValue('')
    edit('运行时长（分钟）', '125')
    edit(/申请用途/, '双卡训练')
    fireEvent.click(screen.getByRole('button', {name:/工作区.*交互调试/}))
    expect(screen.getByLabelText(/申请用途/)).toHaveValue('交互调试')
    expect(screen.getByLabelText('整卡数量')).toHaveValue(1)
    fireEvent.click(screen.getByRole('button', { name: /GPU 任务.*单次训练/ }))
    const send = await screen.findByRole('button', {name:'提交申请'})
    await waitFor(()=>expect(send).toBeEnabled())
    expect(screen.getByLabelText(/申请用途/)).toHaveValue('双卡训练')
    fireEvent.click(send)
    await screen.findByRole('link', {name:'查看申请'})
    expect(api.createRequest).toHaveBeenCalledWith({ pool:'gpu-standard',gpu_tier:'standard',gpu_count:2,
      gpu_scope:'training', duration_seconds:7500,reason:'双卡训练' }, expect.any(String))
  })

  it('prefills only a valid, covered run without submitting or exposing preferences in the URL', async () => {
    open(manual)
    await screen.findByText('已有匹配的训练额度')
    edit('运行时长（分钟）', '125')
    edit('显卡总数', '2')
    fireEvent.click(screen.getByRole('link',{name:'新建 GPU 任务'}))
    expect(await screen.findByLabelText('最长运行时间（分钟）')).toHaveValue(125)
    expect(screen.getByRole('button',{name:'2 张'})).toHaveAttribute('aria-pressed','true')
    expect(window.location.search).toBe('')
    expect(api.createRequest).not.toHaveBeenCalled()
    expect(api.submitTraining).not.toHaveBeenCalled()
  })

  it('checks eligibility again when shortening a fixed request, without losing the typed reason', async () => {
    api.getMe.mockResolvedValue({...account(0),training_allowance:{standard_cards:1,max_minutes:480}})
    open(trainingRequest(490))
    await screen.findByLabelText(/申请用途/)
    edit(/申请用途/, '需要长时间运行')
    edit('运行时长（分钟）', '480')
    expect(screen.getByText('已有匹配的训练额度')).toBeVisible()
    edit('运行时长（分钟）', '481')
    expect(screen.getByLabelText(/申请用途/)).toHaveValue('需要长时间运行')
    await waitFor(()=>expect(screen.getByRole('button',{name:'提交申请'})).toBeEnabled())
    expect(api.createRequest).not.toHaveBeenCalled()
  })

  it.each(['&cards=1.1', '&cards=3', '&cards=1&cards=2', '&pool=cpu'])('refuses an invalid fixed link %s',async suffix=>{
    open(manual+suffix)
    await screen.findByText('当前没有匹配的训练配置')
    expect(screen.queryByLabelText('工作区类型')).toBeNull()
    expect(api.listMyRequests).not.toHaveBeenCalled()
  })

  it('selects a matching premium environment and discards untrusted hints and unavailable hardware', () => {
    const premium = {...t4, gpu_tier:'premium' as const, environment:'new-base',max_cards:4}
    const earlier = {...premium, environment:'older', max_cards:1}
    const profiles = [t4,earlier,premium]
    const me = account(0) as unknown as Me
    me.pools = me.pools.map(p=>({...p,open:true}))
    me.grants = [{id:'approved',state:'ACTIVE',uses_consumed:0,subject_id:me.subject.coder_user_id,
      valid_from:new Date(Date.now()-1000).toISOString(), valid_until:new Date(Date.now()+60000).toISOString(),
      run_seconds:1200, spec:{pool:'gpu-premium',gpu_scope:'training',max_concurrent:1,max_uses:1,
        max_spec:{gpu_standard:0,gpu_premium:4}}}] as Me['grants']
    const choice = approvedRun(me,'approved')
    expect(choice).toEqual({tier:'premium',cards:4,minutes:20})
    expect(cardLimit(profiles,'premium')).toBe(4)
    const dirty = {...choice,command:'foreign',project:'other',requirements:true,environment:'older'}
    expect(requestedRun(me,profiles,dirty)).toEqual({...initialDraft,gpu_tier:'premium',gpu_count:4,
      minutes:20,environment:'new-base'})
    expect(requestedRun(me, [t4,earlier],dirty)).toBeNull()
    expect(requestedRun(me, profiles,{...dirty,minutes:21})).toBeNull()
    expect(requestedRun(me, profiles,{...dirty,cards:1.1})).toBeNull()
    expect(requestedRun({...me,grants:[]},profiles,dirty)).toBeNull()
  })
})

describe('certified two-host training', () => {
  const profile = { ...t4, pairs: [{ cards: 4, slots: [{ cards: 4, cpu: 4, memory_gib: 8 }] }] }
  const supported = { ...caps, profiles: [profile], examples: ['linear'] }
  const draft = { ...initialDraft, node_count: 2 as const, gpu_count: 4, cpu: 2, memory_gib: 4,
    launcher: 'torchrun' as const, project: 'experiments/test' }

  it('does not infer missing shapes or combine the capacity of unrelated GPUs', () => {
    expect(cardChoices(supported.profiles, 'standard')).toEqual([1, 2, 4])
    expect(cardChoices([{ ...profile, pairs: [{ cards: 3, slots: [] }] }], 'standard')).toEqual([1, 2])
    expect(hardwareSelection(supported, draft).capacity.ready).toBe(true)
    expect(hardwareSelection(supported, { ...draft, cpu: 6 }).capacity.ready).toBe(false)
    expect(hardwareSelection(supported, { ...draft, node_count: 1 }).issue).toBeTruthy()
    expect(hardwareSelection(caps, draft).issue).toBeTruthy()
    expect(hardwareSelection({ ...caps, profiles: [{ ...profile, pairs: [{ cards: 4, slots: [] }] }] },
      draft).capacity.ready).toBe(false)
    expect(() => trainingSpec({ ...draft, cpu: 3 }, 'student')).toThrow(/双机/)
    const spec = trainingSpec(draft, 'student')
    expect(distributedCommand(showCommand(spec))).toMatchObject({
      gpu_count: 4, node_count: 2, launcher: 'torchrun', command: 'train.py',
    })
  })

  it('fits custom job memory to process count, account cap and manual edits', () => {
    const GiB = 2 ** 30
    expect(pairBudget(initialDraft, 4, 32 * GiB)).toEqual({ cpu: 2, memory_gib: 8 })
    expect(pairBudget(initialDraft, 4, 7 * GiB)).toEqual({ cpu: 2, memory_gib: 6 })
    expect(pairBudget(initialDraft, 4, 4 * GiB)).toEqual({ cpu: 2, memory_gib: 4 })
    expect(pairBudget(initialDraft, 8, 32 * GiB)).toEqual({ cpu: 2, memory_gib: 16 })
    expect(pairBudget({ cpu: 6, memory_gib: 4 }, 4, 32 * GiB)).toEqual({ cpu: 6, memory_gib: 4 })
    expect(pairBudget({ cpu: 4, memory_gib: 20 }, 4, 32 * GiB)).toEqual({ cpu: 4, memory_gib: 20 })
  })

  it('uses the same pair defaults for approved jobs and keeps a smaller explicit split', async () => {
    const student = account(4)
    expect(requestedRun(student as Me, supported.profiles, { tier: 'standard', cards: 4, minutes: 5 }))
      .toMatchObject({ cpu: 2, memory_gib: 8, node_count: 2, gpu_count: 4 })
    api.getMe.mockResolvedValue(student)
    api.trainingCapabilities.mockResolvedValue(supported)
    open()
    const pair = await screen.findByRole('button', { name: '双机 4 张' })
    fireEvent.click(pair)
    fireEvent.change(screen.getByLabelText('内存总计（GiB）'), { target: { value: '4' } })
    fireEvent.click(pair)
    expect(await screen.findByText('每台分配 1 核 CPU · 2 GiB 内存')).toBeVisible()
  })

  it('preserves manual arguments, distributes total resources and can return to one GPU', async () => {
    api.getMe.mockResolvedValue(account(4))
    api.trainingCapabilities.mockResolvedValue(supported)
    open()
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: 'research/model' } })
    fireEvent.change(screen.getByLabelText('运行命令'), { target: { value: 'python train.py --fold 4' } })
    fireEvent.click(screen.getByRole('button', { name: '双机 4 张' }))
    expect(screen.queryByRole('button', { name: '3 张' })).toBeNull()
    expect(screen.getByText('两台均可用')).toBeVisible()
    const sharded = screen.getByRole('link', { name: '下载 FSDP 分片示例' })
    expect(sharded).toHaveAttribute('download', 'train_fsdp.py')
    expect(decodeURIComponent(sharded.getAttribute('href')!.split(',')[1])).toBe(fsdp)
    expect(fsdp).toContain('fully_shard(model.block)')
    expect(screen.getByRole('link', { name: '下载 DDP 示例' })).toHaveAttribute('download', 'train_ddp.py')
    expect(screen.getByText('每台分配 1 核 CPU · 4 GiB 内存')).toBeVisible()
    const submit = screen.getByRole('button', { name: '提交任务' })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(submit)
    await waitFor(() => expect(api.submitTraining).toHaveBeenCalledTimes(1))
    expect(api.submitTraining.mock.calls[0][0]).toMatchObject({ project: 'research/model', script: 'train.py',
      args: ['--fold', '4'], gpu_count: 4, node_count: 2, launcher: 'torchrun', cpu: 2, memory_gib: 8 })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: '1 张' }))
    expect(screen.queryByRole('link', { name: '下载 FSDP 分片示例' })).toBeNull()
    fireEvent.click(submit)
    await waitFor(() => expect(api.submitTraining).toHaveBeenCalledTimes(2))
    expect(api.submitTraining.mock.calls[1][0].node_count).toBeUndefined()
  })

  it('checks minimum pair resources before applying but keeps single-host options', async () => {
    const student = account(0)
    student.usage.limits.cpu_millicores = 1000
    api.getMe.mockResolvedValue(student)
    api.trainingCapabilities.mockResolvedValue(supported)
    expect(cardChoices([profile], 'standard', student)).toEqual([1, 2])
    open('/training/new?example=linear')
    fireEvent.click(await screen.findByRole('button', { name: '双机 4 卡' }))
    expect(await screen.findByText(/双机训练至少需要 2 核 CPU 和 4 GiB 内存/)).toBeVisible()
    expect(screen.queryByRole('link', { name: '申请 4 张 GPU' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '双卡 DDP' }))
    expect(await screen.findByRole('link', { name: '申请 2 张 GPU' })).toBeVisible()
    expect(api.createRequest).not.toHaveBeenCalled()
  })

  it('blocks an old pair request link if RAM no longer fits', async () => {
    const student = account(0)
    student.usage.limits.memory_bytes = 2 * 2 ** 30
    api.getMe.mockResolvedValue(student)
    api.trainingCapabilities.mockResolvedValue(supported)
    open(trainingRequest(5, 4))
    expect(await screen.findByText(/双机训练至少需要 2 核 CPU 和 4 GiB 内存/)).toBeVisible()
    expect(screen.queryByRole('button', { name: '提交申请' })).toBeNull()
  })

  it('opens the paired example and requests one grant for the whole job', async () => {
    api.getMe.mockResolvedValue(account(0))
    api.trainingCapabilities.mockResolvedValue(supported)
    open('/training/new?example=linear')
    fireEvent.click(await screen.findByRole('button', { name: '双机 4 卡' }))
    expect(await screen.findByRole('link', { name: '申请 4 张 GPU' })).toHaveAttribute(
      'href', '/lab' + trainingRequest(5, 4))
  })
})
