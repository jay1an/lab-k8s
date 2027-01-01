import { state, user, task, spec, job, caps, me, go } from './trainingSession'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { refreshPortalData } from '../lib/refresh'
import { describe, it, expect, vi } from 'vitest'
import meBasic from '../fixtures/me/me-basic.json'
import { draftFor, initialDraft, literalArgs, prefilled, showCommand, trainingSpec } from '../lib/trainingInput'
import { ApiError, LiveApi } from '../api/client'
import { isRunningJob, trainingReason } from '../api/training'
import type { TrainingJob } from '../api/training'
import App from '../App'
import { linear as exampleScript } from '../examples'
import { duration } from '../components/TrainingStatus'
import { TrainingLogs } from '../components/TrainingLogs'
import { outputHref } from '../components/TrainingOutput'
import { DEMO_LINK_POLICY } from '../lib/linkPolicy'
import workspaces from '../fixtures/resources/workspaces-own-synthetic.json'
import connections from '../fixtures/resources/connections-synthetic.json'

const encode = (value: any) => '#train=' + btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(value)))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/, '')

describe('First GPU training example', () => {
  it('opens the tutorial from empty history with the actual script, without a submission', async () => {
    go('')
    state.api.trainingCapabilities.mockResolvedValue({ ...caps, exchange: true })
    state.api.getStorageAccess = vi.fn().mockResolvedValue({ exchange_bytes: 1000, models: false, datasets: false })
    render(<App />)
    fireEvent.click(await screen.findByRole('link', { name:'用示例跑第一次训练' }))
    const download = await screen.findByRole('link', { name:'下载 train.py' })
    expect(download).toBeVisible()
    expect(download).toHaveAttribute('download', 'train.py')
    expect(decodeURIComponent(download.getAttribute('href')!.split(',')[1])).toBe(exampleScript)
    expect(document.querySelectorAll('details[open]')).toHaveLength(1)
    expect(screen.getByRole('button', { name:'从网盘提交' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/全程无需启动工作区/)).toBeVisible()
    expect(screen.queryByText(/lab train python/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name:'从工作区提交' }))
    expect(screen.getByText('lab train python train.py --epochs 20')).toBeVisible()
    expect(screen.queryByText(/全程无需启动工作区/)).toBeNull()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })

  it('keeps the Home instructions when training has no Exchange access', async () => {
    window.history.replaceState(null, '', '/lab/guide?topic=training')
    state.api.getStorageAccess = vi.fn().mockResolvedValue({ exchange_bytes: 1000, models: false, datasets: false })
    render(<App />)
    expect(await screen.findByText('lab train python train.py --epochs 20')).toBeVisible()
    expect(screen.queryByText('从网盘提交')).toBeNull()
    expect(screen.getByText('新建 GPU 任务')).toHaveAttribute('href','/lab/training/new')
  })

  it('does not open a disabled training section via a bookmarked link', async () => {
    window.history.replaceState(null, '', '/lab/guide?topic=training')
    state.api.trainingCapabilities.mockResolvedValue({ ...caps, enabled:false })
    render(<App />)
    expect(await screen.findByText(/同一个实验室账号登录/)).toBeVisible()
    expect(screen.queryByText('下载 train.py')).toBeNull()
  })
})

describe('GPU task inputs', () => {
  it('round-trips an input under the project from a terminal link and from a previous task', () => {
    const data = { ...spec, input: spec.project + '/数据/训练 样本' }
    for (const d of [prefilled(encode(data), user), draftFor(data)]) {
      expect(d).toMatchObject({ inputBase: 'project', input: '数据/训练 样本' })
      expect(trainingSpec(d, user)).toEqual(data)
      expect(trainingSpec({ ...d, project: '~/项目2', input: './数据/训练 样本/' }, user).input).toBe('项目2/数据/训练 样本')
    }
    const other = { ...spec, input: spec.project + '-2/数据' }
    expect(draftFor(other)).toMatchObject({ inputBase:'home', input:other.input })
    expect(trainingSpec(draftFor(other), user)).toEqual(other)
    expect(trainingSpec({ ...draftFor(data), input:'' }, user)).not.toHaveProperty('input')
  })
  it('validates the final combined path and keeps the script in the code copy', () => {
    const local = { ...initialDraft, project:'demo', inputBase:'project' as const }
    for (const input of ['/tmp', '$HOME/data', '~/data', './', '../data', 'a//b', 'x/'.repeat(11)+'data']) {
      expect(() => trainingSpec({ ...local, input }, user)).toThrow()
    }
    for (const d of [
      { ...local, input:'data', command:'python ./data/train.py' },
      { ...local, inputBase:'home' as const, input:'~/demo/data/',command:'python data/train.py' },
    ]) expect(() => trainingSpec(d, user)).toThrow('运行脚本在只读数据目录内')
    expect(trainingSpec({ ...local, input:'data', command:'python data2/train.py' }, user).input).toBe('demo/data')
  })
  it('preserves exact argv and normalizes Coder home, no shell', () => {
    const parts = ['a b', 'c"d', '\\', '', 'abc', '中文', "a'", '$HOME']
    expect(literalArgs(showCommand({ script: 'train.py', args: parts }))).toEqual(['train.py',...parts])
    expect(literalArgs("python3 train.py 'x y' a\\ b")).toEqual(['train.py','x y','a b'])
    expect(trainingSpec({ ...draftFor(spec), project: '/home/' + user + '/' + spec.project, input: '~/images/' }, user)).toEqual(spec)
    expect(prefilled(encode(spec),user)).toEqual(draftFor(spec))
  })
  it('rejects invalid paths, malformed quotes, secret flags and out-of-budget requests', () => {
    for (const project of ['', '.', '/tmp', '../home', '.ssh', 'LabRuns/1', 'a//b', '/home/other/test']) {
      expect(() => trainingSpec({ ...initialDraft,project }, user)).toThrow()
    }
    for (const command of ['train.py | cat', 'bash test.py', 'x.py "x', 'x.py --api-key abc','x.py --token=123','python main.py; pwd','x.py ' + '字'.repeat(200)]) {
      expect(() => trainingSpec({ ...initialDraft,project:'x',command },user)).toThrow()
    }
    expect(() => prefilled(encode({ ...spec, cpu: 9 }),user)).toThrow()
    expect(() => prefilled('#train=.',user)).toThrow()
    expect(() => prefilled(encode({ ...spec,args: ['a\nb'] }), user)).toThrow()
  })
  it('uses the lab CSRF header and a stable key for submission', async () => {
    const api = new LiveApi()
    const fetch = vi.fn(async (_path: any, _options: any) => new Response(JSON.stringify(job), { status: 201 }))
    vi.stubGlobal('fetch', fetch)
    await expect(api.submitTraining(spec,task)).rejects.toMatchObject({ status: 401 })
    expect(fetch).not.toHaveBeenCalled()
    api.setCsrfToken('from-me')
    await api.submitTraining(spec,task)
    const [path,opts] = fetch.mock.calls[0]
    expect(path).toMatch(/\/training\/jobs$/)
    expect(opts.headers).toMatchObject({ 'Idempotency-Key': task,'X-Lab-CSRF':'from-me' })
    expect(JSON.parse(opts.body)).toEqual(spec)
  })
})

describe('one draft per signed-in tab', () => {
  const command = 'python run.py --name "实验七"'
  const path = '还未提交/试验七'
  async function edit() {
    render(<App />)
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: path } })
    fireEvent.change(screen.getByLabelText('运行命令'), { target: { value: command } })
    await waitFor(() => expect(screen.getByRole('button', { name: '提交任务' })).toBeEnabled())
  }
  async function leave() {
    fireEvent.click(document.querySelector('.task-back')!)
    return screen.findByRole('link', { name: '继续填写' })
  }
  it('keeps edits across sections, never writes them to storage, discards on Cancel', async () => {
    await edit()
    fireEvent.click(await leave())
    expect(await screen.findByLabelText('项目目录')).toHaveValue(path)
    expect(screen.getByLabelText('运行命令')).toHaveValue(command)
    for (const storage of [localStorage, sessionStorage]) {
      expect(JSON.stringify(storage)).not.toMatch(/还未提交|实验七|run\.py/)
    }
    fireEvent.click(screen.getByRole('button', { name: '取消' }))
    fireEvent.click(await screen.findByRole('link', { name: '新建任务' }))
    expect(await screen.findByLabelText('项目目录')).toHaveValue('')
    expect(screen.getByLabelText('运行命令')).toHaveValue(initialDraft.command)
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })
  it('keeps the retry key during navigation when no response arrived', async () => {
    state.api.submitTraining.mockRejectedValue(new Error('response lost'))
    await edit()
    const submit = () => screen.getByRole('button', { name: '提交任务' })
    fireEvent.click(submit())
    await waitFor(() => expect(submit()).toBeEnabled())
    fireEvent.click(await leave())
    await waitFor(() => expect(submit()).toBeEnabled())
    fireEvent.click(submit())
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledTimes(2))
    const [first, second] = state.api.submitTraining.mock.calls
    expect(first[1]).toBeTruthy()
    expect(second).toEqual(first)
  })
  it('prevents duplicate submissions across navigation and clears on late success', async () => {
    let accept!: (value: TrainingJob) => void
    state.api.submitTraining.mockReturnValue(new Promise(resolve => { accept = resolve }))
    await edit()
    fireEvent.click(screen.getByRole('button', { name: '提交任务' }))
    fireEvent.click(await leave())
    expect(await screen.findByRole('button', { name: '提交中…' })).toBeDisabled()
    expect(screen.getByLabelText('项目目录')).toBeDisabled()
    await leave()
    await act(async () => accept(job))
    expect(await screen.findByRole('link', { name: '新建任务' })).toBeVisible()
    expect(state.api.submitTraining).toHaveBeenCalledOnce()
  })
  it('clears the previous draft on account change', async () => {
    await edit()
    state.api.getMe.mockResolvedValue({ ...me, subject: { ...me.subject,
      coder_user_id: '22222222-2222-4222-8222-222222222222', username: 'other' } })
    act(() => refreshPortalData())
    await waitFor(() => expect(screen.getByLabelText('项目目录')).toHaveValue(''))
    expect(screen.getByLabelText('运行命令')).toHaveValue(initialDraft.command)
  })
  it('shows explicit parameters on a new run and keeps previous edits until changed', async () => {
    await edit()
    await leave()
    act(() => {
      window.history.pushState({ key: 'retry' }, '', '/lab/training/new?from=' + task)
      window.dispatchEvent(new PopStateEvent('popstate'))
    })
    expect(await screen.findByLabelText('项目目录')).toHaveValue(spec.project)
    fireEvent.click(await leave())
    expect(await screen.findByLabelText('项目目录')).toHaveValue(path)
  })
})

describe('GPU task screens', () => {
  it('switches input roots while showing the full path, preserving the existing API contract', async () => {
    render(<App />)
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: '~/实验一' } })
    const source = screen.getByLabelText('数据目录位置')
    expect(source).toHaveValue('home')
    const path = screen.getByLabelText('只读数据目录')
    fireEvent.change(path, { target: { value: 'data' } })
    expect(screen.getByText('~/data')).toBeVisible()
    fireEvent.change(source, { target: { value: 'project' } })
    expect(screen.getByText('~/实验一/data')).toBeVisible()
    fireEvent.change(screen.getByLabelText('项目目录'), {target:{value:'实验二'}})
    expect(screen.getByText('~/实验一/data')).toBeVisible()
    expect(screen.getByRole('button', {name:'提交任务'})).toBeDisabled()
    fireEvent.click(screen.getByRole('button', {name:'改用新项目下的 data'}))
    expect(screen.getByText('~/实验二/data')).toBeVisible()
    const submit = screen.getByRole('button', { name:'提交任务' })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.change(screen.getByLabelText('运行命令'), {target:{value:'python data/train.py'}})
    fireEvent.click(submit)
    expect(await screen.findByText(/运行脚本在只读数据目录内/)).toBeVisible()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
    fireEvent.change(screen.getByLabelText('运行命令'), {target:{value:'python train.py'}})
    fireEvent.click(submit)
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledWith({
      project:'实验二', input:'实验二/data', script:'train.py', args:[], requirements:false, cpu:1, memory_gib:2, minutes:60,
    }, expect.any(String)))
  })
  it('shows the in-project folder when reusing parameters, and resets it for an external input', async () => {
    const nested = {...spec, input:spec.project+'/data'}
    go('/new' + encode(nested))
    state.api.listTrainingJobs.mockResolvedValue({items:[{ ...job, status:'succeeded' }]})
    render(<App />)
    expect(await screen.findByLabelText('数据目录位置')).toHaveValue('project')
    expect(screen.getByLabelText('只读数据目录')).toHaveValue('data')
    fireEvent.change(screen.getByLabelText('项目目录'), {target:{value:'one.py'}})
    expect(screen.getByLabelText('单个脚本')).toHaveValue('one.py')
    expect(screen.getByText('项目已更换，确认数据来源')).toBeVisible()
    fireEvent.click(await screen.findByRole('button',{ name:'复用参数' }))
    fireEvent.click(await screen.findByText('填入'))
    expect(screen.getByLabelText('项目目录')).toHaveValue(spec.project)
    expect(screen.queryByText('项目已更换，确认数据来源')).toBeNull()
    expect(screen.queryByText('沿用原命令')).toBeNull()
    expect(screen.getByLabelText('数据目录位置')).toHaveValue('home')
    expect(screen.getByLabelText('只读数据目录')).toHaveValue(spec.input)
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })
  it('keeps job history and navigation scoped to enabled accounts', async () => {
    state.api.trainingCapabilities.mockResolvedValue({ ...caps, enabled: false })
    render(<App />)
    expect(await screen.findByText('当前账号未开通 GPU 任务')).toBeInTheDocument()
    expect(screen.queryByRole('link',{ name: 'GPU 任务' })).toBeNull()
    expect(state.api.listTrainingJobs).not.toHaveBeenCalled()
  })
  it('shows a direct request for members without an allowance', async () => {
    state.api.getMe.mockResolvedValue({ ...meBasic, grants: [], csrf_token:'qa' })
    render(<App />)
    expect(await screen.findByRole('link',{ name:'申请 GPU' })).toHaveAttribute('href','/lab/requests/new?pool=gpu-standard&for=training&minutes=60')
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })
  it('prefills the review form from a terminal link and submits only on click', async () => {
    go('/new' + encode(spec))
    render(<App />)
    expect(await screen.findByLabelText('项目目录')).toHaveValue(spec.project)
    const button = screen.getByRole('button',{ name:'提交任务' })
    await waitFor(() => expect(button).toBeEnabled())
    expect(state.api.submitTraining).not.toHaveBeenCalled()
    fireEvent.click(button)
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledWith(spec,expect.stringMatching(/^[a-f0-9-]{36}$/)))
    expect(await screen.findByText(/loss=0.1/)).toHaveTextContent('<img src="custom">')
    expect(document.querySelector('img[src="custom"]')).toBeNull()
    expect(window.location.hash).toBe('')
  })
  it('retains the key after an ambiguous failure, changes it for a different draft', async () => {
    state.api.submitTraining.mockRejectedValue(new Error('lost response'))
    render(<App />)
    fireEvent.change(await screen.findByLabelText('项目目录'),{ target: { value: 'project' } })
    const button = screen.getByRole('button',{ name:'提交任务' })
    for (const count of [1,2,3]) {
      await waitFor(() => expect(button).toBeEnabled())
      if (count === 3) fireEvent.change(screen.getByLabelText('项目目录'),{ target: { value:'changed' } })
      fireEvent.click(button)
      await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledTimes(count))
    }
    const calls = state.api.submitTraining.mock.calls
    expect(calls[0][1]).toBe(calls[1][1])
    expect(calls[1][1]).not.toBe(calls[2][1])
  })
  it.each(['CPU','GPU'])('排队等 %s 额度仅列出本人占用该资源的工作区，不自动停机', async kind => {
    go('/' + task)
    const mine = { ...workspaces.items[0], owner_id: me.subject.coder_user_id }
    const cpu = { ...mine, id: 'cpu-only', name: 'dev-cpu', base_gpu_cards: 0, extra_gpu_cards: 0 }
    state.api.getMe.mockResolvedValue({ ...me, usage: { ...me.usage,
      usage:{ ...me.usage.usage, workspaces:2, gpu_standard:1 },
      effective:{ ...me.usage.effective, cpu_millicores:kind==='CPU'?0:4000 },
    } })
    state.api.getTrainingJob.mockResolvedValue({ ...job, status:'queued', reason:'waiting_for_quota' })
    state.api.listMyWorkspaces = vi.fn().mockResolvedValue({ items: [
      mine, cpu, { ...mine, id:'foreign', name:'other', owner_id:'unrelated' },
      { ...mine, id:'stopped', name:'idle', status:'stopped' },
    ] })
    render(<App />)
    await screen.findByText(mine.name)
    expect(!!screen.queryByText(cpu.name)).toBe(kind==='CPU')
    expect(screen.queryByText('other')).toBeNull()
    expect(screen.queryByText('idle')).toBeNull()
    expect(screen.queryByRole('button', {name:'停止'})).toBeNull()
    expect(state.api.cancelTraining).not.toHaveBeenCalled()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })
  it('shows elapsed queue time and node constraints separately from a personal quota', async () => {
    go('/' + task)
    state.api.getTrainingJob.mockResolvedValue({ ...job, status: 'queued', reason: 'waiting_for_node_memory',
      queued_at: new Date(Date.now() - 122000).toISOString() })
    render(<App />)
    expect(await screen.findByText(/等待同一台机器腾出足够的内存/)).toBeVisible()
    expect(screen.getByText('已排队').nextElementSibling?.textContent).toMatch(/^2 分 /)
    expect(screen.queryByText('运行时长')).toBeNull()
    expect(screen.queryByRole('link', { name: '管理工作区' })).toBeNull()
  })

  it('does not create a second job while one is queued', async () => {
    const queued = { ...job, status:'queued', reason:'waiting_for_quota' } as const
    expect(isRunningJob(queued)).toBe(true)
    expect(trainingReason(queued)).toContain('CPU')
    state.api.listTrainingJobs.mockResolvedValue({ items:[queued] })
    render(<App />)
    expect(await screen.findByRole('link',{name:/已有任务/})).toHaveAttribute('href','/lab/training/'+task)
    expect(screen.getByRole('button',{name:'提交任务'})).toBeDisabled()
  })
})

describe('GPU task allowance, including a busy interactive workspace',()=>{
  const qty={...me.usage.limits,gpu_standard:0}
  const allowance={
    subject_id:me.subject.coder_user_id,valid_from:new Date(Date.now()-60_000).toISOString(),
    valid_until:new Date(Date.now()+7200_000).toISOString(),id:'g1',state:'ACTIVE',uses_consumed:0,
    spec:{pool:'gpu-standard',gpu_scope:'tier_extra',max_uses:5,max_concurrent:1,
      max_spec:{gpu_standard:1,gpu_premium:0,cpu_millicores:2000,memory_bytes:4*2**30,gpu_type_id:'tesla-t4-16gb'}},
  }
  it.each([
    {valid_until:new Date(Date.now()+3599_000).toISOString()},
    {workspace_id:task}, {subject_id:'someone-else'}, {valid_from:allowance.valid_until}, {valid_until:allowance.valid_from},
    {revoked_at:allowance.valid_from}, {uses_consumed:5},
    {spec:{...allowance.spec,gpu_scope:'tier'}},
    {spec:{...allowance.spec,gpu_scope:'type',max_spec:{...allowance.spec.max_spec,gpu_type_id:'other'}}},
    {spec:{...allowance.spec,gpu_scope:'type',max_spec:{...allowance.spec.max_spec,cpu_millicores:500}}},
  ])('does not offer T4 submission on an inapplicable grant %#',async patch=>{
    state.api.getMe.mockResolvedValue({...me,usage:{...me.usage,limits:qty},grants:[{...allowance,...patch}]})
    render(<App/>)
    await screen.findByRole('link',{name:'申请 GPU'})
    expect(screen.queryByRole('button',{name:'提交任务'})).not.toBeInTheDocument()
  })
  it('warns about held CPU, RAM and T4 but permits queuing',async()=>{
    state.api.getMe.mockResolvedValue({...me, usage:{...me.usage,
      usage:{...me.usage.usage,gpu_standard:1}, effective:{...me.usage.effective,cpu_millicores:0,memory_bytes:0,gpu_standard:0}}})
    render(<App/>)
    await screen.findByText(/CPU、内存、GPU 额度已占用/)
    expect(screen.getByRole('link',{name:'管理工作区'})).toHaveAttribute('href','/lab/workspaces')
    await waitFor(()=>expect(screen.getByRole('button',{name:'提交任务'})).toBeEnabled())
  })
  it('does not claim a temporary expiry when the account still has a base card',async()=>{
    state.api.getMe.mockResolvedValue({...me,grants:[allowance],usage:{...me.usage,effective:{...me.usage.effective,gpu_standard:1}}})
    render(<App/>)
    await screen.findByText(/训练结束或达到时限/)
    expect(screen.queryByText(/临时授权至/)).not.toBeInTheDocument()
  })
  it('单次训练批准短于一小时时，新任务默认使用批准时长，允许继续编辑', async () => {
    state.api.getMe.mockResolvedValue({ ...me, usage: { ...me.usage, limits: qty },
      training_allowance: { standard_cards: 0, max_minutes: 0 }, grants: [{
        ...allowance, spec: { ...allowance.spec, gpu_scope: 'training', max_uses: 1 }, run_seconds: 1800,
        valid_until: new Date(Date.now() + 5 * 60000).toISOString(),
      }] })
    render(<App />)
    const duration = await screen.findByLabelText('最长运行时间（分钟）')
    expect(duration).toHaveValue(30)
    expect(screen.queryByRole('link', { name: '申请 GPU' })).toBeNull()
    fireEvent.change(duration, { target: { value: '31' } })
    expect(await screen.findByRole('link', { name: '申请 GPU' })).toHaveAttribute('href', '/lab/requests/new?pool=gpu-standard&for=training&minutes=31')
  })

  async function reviewOnce() {
    const grant = {
      ...allowance, id: crypto.randomUUID(), run_seconds: 7200,
      valid_until: new Date(Date.now() + 5 * 60000).toISOString(),
      spec: { ...allowance.spec, gpu_scope: 'training', max_uses: 1 },
    }
    const person = {
      ...me, usage: { ...me.usage, limits: qty }, grants: [grant],
      training_allowance: { standard_cards: 0, max_minutes: 0 },
    }
    state.api.getMe.mockResolvedValue(person)
    render(<App />)
    const project = await screen.findByLabelText('项目目录')
    fireEvent.change(project, { target: { value: 'projects/初稿' } })
    const submit = await screen.findByRole('button', { name: '用单次授权提交' })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(submit)
    const confirm = screen.getByRole('button', { name: '确认提交' })
    return { project, person, grant, confirm }
  }

  it('确认时已过有效期，下一次定时刷新之前也不能发送原申请', async () => {
    const { grant, confirm } = await reviewOnce()
    const now = vi.spyOn(Date, 'now').mockReturnValue(Date.parse(grant.valid_until))
    try {
      await act(async () => { fireEvent.click(confirm) })
      expect(state.api.submitTraining).not.toHaveBeenCalled()
      expect(screen.queryByRole('button', { name: '确认提交' })).toBeNull()
    } finally {
      now.mockRestore()
    }
  })

  it('项目在确认期间变化时，不能提交旧项目或对新项目沿用确认', async () => {
    const { project } = await reviewOnce()
    fireEvent.change(project, { target: { value: 'projects/定稿' } })
    expect(screen.queryByRole('button', { name: '确认提交' })).toBeNull()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })

  it('同一授权的可用时长改变，确认页也要求重新核对', async () => {
    const { person, grant } = await reviewOnce()
    state.api.getMe.mockResolvedValue({ ...person, grants: [{ ...grant, run_seconds: 5400 }] })
    act(refreshPortalData)
    await screen.findByText('任务条件已变化，请返回后重新确认。')
    expect(screen.queryByRole('button', { name: '确认提交' })).toBeNull()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })

  it('从授权进入只使用点选的那一份，额度失效不替换为其他授权', async () => {
    const selected = crypto.randomUUID()
    const single = { ...allowance, id: selected, spec: { ...allowance.spec, gpu_scope: 'training', max_uses: 1 },
      run_seconds: 300 }
    const other = { ...single, id: crypto.randomUUID(), run_seconds: 7200,
      valid_until: new Date(Date.now() + 600000).toISOString() }
    const person = { ...me, usage: { ...me.usage, limits: qty },
      training_allowance: { standard_cards: 0, max_minutes: 0 } }
    state.api.getMe.mockResolvedValue({ ...person, grants: [other, single] })
    window.history.replaceState({ usr: { selectedApproval: selected } }, '', '/lab/training/new')
    render(<App />)
    const minutes = await screen.findByLabelText('最长运行时间（分钟）')
    expect(minutes).toHaveValue(5)
    const project = screen.getByLabelText('项目目录')
    fireEvent.change(project, { target: { value: 'projects/模型验证' } })
    fireEvent.change(minutes, {target:{value:'120'}})
    fireEvent.click(await screen.findByRole('button', { name: '按获批额度填写' }))
    expect(minutes).toHaveValue(5)
    expect(project).toHaveValue('projects/模型验证')
    const submit = await screen.findByRole('button', { name: '用单次授权提交' })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(submit)
    expect(screen.getByRole('dialog')).toHaveTextContent('最长 5 分钟')
    state.api.getMe.mockResolvedValue({ ...person, grants: [other] })
    act(() => refreshPortalData())
    await screen.findByText('任务条件已变化，请返回后重新确认。')
    fireEvent.click(screen.getByRole('button', { name: '返回编辑' }))
    expect(screen.getByText(/所选授权已不可用/)).toBeInTheDocument()
    expect(project).toHaveValue('projects/模型验证')
    expect(screen.queryByRole('button',{name:'用单次授权提交'})).not.toBeInTheDocument()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })
  it('挂起单卡任务时，保留另一份双卡批准', async () => {
    state.api.getMe.mockResolvedValue({ ...me, usage: { ...me.usage, limits: qty,
      usage: { ...me.usage.usage, gpu_standard: 1 } },
      training_allowance: { standard_cards: 1, max_minutes: 480 }, grants: [{
        ...allowance, spec: { ...allowance.spec, gpu_scope: 'training', max_uses: 1,
          max_spec: { ...allowance.spec.max_spec, gpu_standard: 2 } }, run_seconds: 7200,
      }] })
    render(<App />)
    await screen.findByText(/GPU 额度已占用/)
    fireEvent.change(screen.getByLabelText('项目目录'), { target: { value: 'projects/实验' } })
    fireEvent.click(screen.getByRole('button', { name: '提交任务' }))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledOnce())
    expect(state.api.submitTraining.mock.calls[0][0]).not.toHaveProperty('training_grant_id')
  })

  it('只使用确认过的单次授权，优先保留双卡批准，复用参数时清除授权', async () => {
    const selected = crypto.randomUUID()
    const single = { ...allowance, id: selected, spec: { ...allowance.spec, gpu_scope: 'training', max_uses: 1 },
      run_seconds: 7200 }
    const pair = { ...single, id: crypto.randomUUID(), valid_until: new Date(Date.now() + 300000).toISOString(),
      spec: { ...single.spec, max_spec: { ...single.spec.max_spec, gpu_standard: 2 } } }
    const person = { ...me, usage: { ...me.usage, limits: qty }, training_allowance: { standard_cards: 0, max_minutes: 0 } }
    state.api.getMe.mockResolvedValue({ ...person, grants: [pair, single] })
    render(<App />)
    fireEvent.change(await screen.findByLabelText('项目目录'), { target: { value: 'projects/实验' } })
    const submit = await screen.findByRole('button', { name: '用单次授权提交' })
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(submit)
    expect(screen.getByRole('dialog')).toHaveTextContent('已批准 1 张 GPU')
    state.api.getMe.mockResolvedValue({ ...person, grants: [pair] })
    act(() => refreshPortalData())
    await screen.findByText('任务条件已变化，请返回后重新确认。')
    expect(screen.queryByRole('button', { name: '确认提交' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '返回编辑' }))
    expect(state.api.submitTraining).not.toHaveBeenCalled()
    state.api.getMe.mockResolvedValue({ ...person, grants: [single] })
    act(() => refreshPortalData())
    await waitFor(() => expect(submit).toBeEnabled())
    fireEvent.click(submit)
    fireEvent.click(screen.getByRole('button', { name: '确认提交' }))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledOnce())
    const submitted = state.api.submitTraining.mock.calls[0][0]
    expect(submitted.training_grant_id).toBe(selected)
    expect(trainingSpec(draftFor(submitted), user)).not.toHaveProperty('training_grant_id')
  })

  it('单卡训练不占工作区授权，超过八小时按完整时长申请', async()=>{
    state.api.getMe.mockResolvedValue({...me,usage:{...me.usage,limits:qty,usage:{...me.usage.usage,gpu_standard:0}},
      training_allowance:{standard_cards:1,max_minutes:480},grants:[allowance]})
    render(<App/>)
    const duration = await screen.findByLabelText('最长运行时间（分钟）')
    fireEvent.change(duration,{target:{value:'480'}})
    expect(screen.queryByRole('link',{name:'申请 GPU'})).toBeNull()
    fireEvent.change(duration,{target:{value:'481'}})
    expect(await screen.findByRole('link',{name:'申请 GPU'})).toHaveAttribute('href','/lab/requests/new?pool=gpu-standard&for=training&minutes=481')
  })
  it.each(['tier_extra','type'])('allows the applicable %s grant and shows its expiry',async scope=>{
    state.api.getMe.mockResolvedValue({...me,usage:{...me.usage,limits:qty},grants:[
      {...allowance,spec:{...allowance.spec,gpu_scope:scope}}]})
    render(<App/>)
    await screen.findByText(/临时授权至/)
    expect(screen.queryByText(/额度已占用/)).not.toBeInTheDocument()
    await waitFor(()=>expect(screen.getByRole('button',{name:'提交任务'})).toBeEnabled())
  })
  it('offers just one create action when empty',async()=>{
    go('')
    render(<App/>)
    await screen.findByRole('link',{name:'新建任务'})
    expect(document.querySelectorAll('main a[href="/lab/training/new"]')).toHaveLength(1)
  })
})


describe('任务记录与输出', () => {
  const done = { ...job, status: 'succeeded', finished_at: job.updated_at }
  const older = { ...done, id: 'fc73c711-e6ae-442b-bcee-49e99cfbf56d', status: 'timed_out',
    spec: { ...spec, project: 'previous', args: ['--lr', '1e-4'] } }
  it('uses separate platform streams and expands only repeated lookup notices', () => {
    const notice = '[W101 10:01:43.467878288 socket.cpp:200] [c10d] The hostname of the client socket cannot be retrieved. err=-3'
    const first = 'rank 0\n[host-b]\ntext from host-a\n' + notice
    const second = 'rank 2\n' + notice + '\nNCCL WARN peer disconnected'
    const current = {
      ...job, spec: { ...job.spec, node_count: 2 }, log_tail: first + '\n' + second,
      placement: { node: 'host-a', peer: { node: 'host-b' } },
      node_logs: [{node: 'host-a', log_tail: first}, {node: 'host-b', log_tail: second}],
    } as TrainingJob
    render(<TrainingLogs job={current} />)
    const output = screen.getByRole('region', { name: '运行日志' }).querySelector('pre')!
    expect(output).toHaveTextContent('rank 0')
    expect(output).toHaveTextContent('NCCL WARN peer disconnected')
    expect(output).not.toHaveTextContent('err=-3')
    fireEvent.click(screen.getByRole('button', { name: /展开 2 条/ }))
    expect(output.textContent).toBe(current.log_tail)
    fireEvent.click(screen.getByRole('button', { name: 'host-b' }))
    expect(output.textContent).toBe(second)
    fireEvent.click(screen.getByRole('button', { name: 'host-a' }))
    expect(output.textContent).toBe(first)
  })

  it('整理文件从已结束任务直达同一目录，收尾中不能整理', async () => {
    go('')
    state.api.listTrainingJobs.mockResolvedValue({ items: [done, { ...older, started_at:job.created_at, status:'stopping' }] })
    state.api.getTrainingJob.mockResolvedValue(done)
    render(<App />)
    const link = await screen.findByRole('link', { name:/整理文件/ })
    expect(link).toHaveAttribute('href', '/lab/training/' + done.id + '#files')
    fireEvent.click(link)
    expect(await screen.findByRole('heading', { name:'本次任务目录' })).toBeVisible()
    expect(screen.getByText('~/LabRuns/' + done.id + '/')).toBeVisible()
    expect(screen.getByRole('button', { name:'复制查看命令' })).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name:'返回训练结果' }))
    expect(screen.getByText('~/LabRuns/' + done.id + '/project')).toBeVisible()
    expect(screen.queryByRole('button', { name:'复制查看命令' })).toBeNull()
  })
  it('缺少结束时刻的历史任务不会继续累加运行时长', () => {
    const started_at = '2026-12-21T08:20:30Z'
    expect(duration({ ...job, started_at, status:'failed' })).toBe('—')
    expect(duration({ ...job, started_at, status:'succeeded', finished_at:'2026-12-21T08:22:33Z' })).toBe('2 分 3 秒')
  })
  it('加载更早记录后本地筛选状态和命令，刷新不丢选项', async () => {
    go('')
    const latest = { items: [done], next_cursor: 'later' }
    state.api.listTrainingJobs.mockResolvedValue(latest).mockResolvedValueOnce(latest)
      .mockResolvedValueOnce({ items: [older], next_cursor: null })
    render(<App />)
    expect(await screen.findByRole('link', { name: /图像分类/ })).toHaveTextContent(spec.project)
    fireEvent.click(screen.getByText('加载更早的任务'))
    await screen.findByText('previous')
    expect(state.api.listTrainingJobs).toHaveBeenNthCalledWith(2, { limit: 20, cursor: 'later' })
    fireEvent.click(screen.getByRole('button', { name: '失败或超时' }))
    expect(screen.queryByRole('link', { name: /图像分类/ })).toBeNull()
    expect(screen.getByText('previous')).toBeVisible()
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: '1E-4' } })
    expect(screen.getByText('previous')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: '刷新' }))
    await waitFor(() => expect(state.api.listTrainingJobs).toHaveBeenCalledTimes(3))
    expect(screen.getAllByText('previous')).toHaveLength(1)
    expect(window.location.href).not.toContain('1E-4')
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'different' } })
    fireEvent.click(screen.getByRole('button', { name: '清空筛选' }))
    expect(screen.getByRole('link', { name: /图像分类/ })).toBeVisible()
    expect(screen.getByText('previous')).toBeVisible()
  })
  it('搜索会继续查更早的页，返回列表保留筛选，搜索内容留在本页', async () => {
    go('')
    state.api.listTrainingJobs.mockImplementation(async ({ cursor }: { cursor?: string }) =>
      cursor ? { items: [older] } : { items: [done], next_cursor: 'next' })
    state.api.getTrainingJob.mockResolvedValue(older)
    render(<App />)
    const search = await screen.findByRole('searchbox')
    fireEvent.change(search, { target: { value: '1E-4' } })
    expect(screen.queryByText('没有符合条件的任务')).toBeNull()
    const link = (await screen.findByText('previous')).closest('a')!
    expect(state.api.listTrainingJobs).toHaveBeenCalledTimes(2)
    expect(state.api.listTrainingJobs).toHaveBeenLastCalledWith({ limit: 20, cursor: 'next' })
    fireEvent.click(screen.getByRole('button', { name: '失败或超时' }))
    fireEvent.click(link)
    await screen.findByText('再次运行')
    fireEvent.click(document.querySelector('.task-back')!)
    expect(await screen.findByRole('searchbox')).toHaveValue('1E-4')
    expect(screen.getByRole('button', { name: '失败或超时' })).toHaveAttribute('aria-pressed', 'true')
    expect((await screen.findByText('previous')).closest('a')).toHaveFocus()
    expect(screen.queryByRole('link', { name: /图像分类/ })).toBeNull()
    expect(JSON.stringify(window.history.state) + window.location.href).not.toContain('1E-4')
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })

  it('每次最多往前查五页，手动继续才读取剩余的 torchrun 任务', async () => {
    go('')
    const distributed = { ...older, spec: { ...older.spec, launcher: 'torchrun', gpu_count: 2 } }
    state.api.listTrainingJobs.mockImplementation(async ({ cursor }: { cursor?: string }) => {
      const page = Number(cursor ?? 0)
      if (page === 6) return { items: [distributed] }
      const items = Array.from({ length: 20 }, (_, i) => ({ ...done, id: String(page * 20 + i) }))
      return { items, next_cursor: String(page + 1) }
    })
    render(<App />)
    fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'torchrun' } })
    const next = await screen.findByRole('button', { name: '继续查找' }, { timeout: 3500 })
    expect(state.api.listTrainingJobs).toHaveBeenCalledTimes(6)
    expect(screen.getByText('已查 120 条，显示 0 条')).toBeVisible()
    expect(screen.queryByText('没有符合条件的任务')).toBeNull()
    fireEvent.click(next)
    expect(await screen.findByText('previous')).toBeVisible()
    const distributedMatch = screen.getByText('torchrun', { selector: 'mark' })
    expect(distributedMatch.closest('small')).toHaveTextContent('× 2 · torchrun')
    expect(screen.getByText('匹配 1 条')).toBeVisible()
    expect(state.api.listTrainingJobs).toHaveBeenCalledTimes(7)
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'train.py' } })
    expect(screen.getByText('匹配 121 条，显示 20 条')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: '继续查找' }))
    expect(screen.getByText('匹配 121 条，显示 40 条')).toBeVisible()
    expect(state.api.listTrainingJobs).toHaveBeenCalledTimes(7)
  })

  it('清空短暂的关键词不补读，循环游标停止并提供重试', async () => {
    go('')
    state.api.listTrainingJobs.mockImplementation(async ({ cursor }: { cursor?: string }) =>
      ({ items: [cursor ? older : done], next_cursor: cursor === 'A' ? 'B' : 'A' }))
    render(<App />)
    const input = await screen.findByRole('searchbox')
    fireEvent.change(input, { target: { value: 'secret-run' } })
    fireEvent.click(screen.getByRole('button', { name: '清空搜索' }))
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 250)) })
    expect(state.api.listTrainingJobs).toHaveBeenCalledTimes(1)
    fireEvent.change(input, { target: { value: 'secret-run' } })
    await screen.findByRole('button', { name: '重试' })
    expect(state.api.listTrainingJobs).toHaveBeenCalledTimes(3)
    expect(JSON.stringify(state.api.listTrainingJobs.mock.calls)).not.toContain('secret-run')
    expect(screen.queryByText('没有符合条件的任务')).toBeNull()
    expect(screen.queryByText('继续查找')).toBeNull()
    state.api.listTrainingJobs.mockResolvedValue({ items: [done] })
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(await screen.findByText('没有符合条件的任务')).toBeVisible()
  })

  it('任务详情会话失效，登录页和浏览器标题均清除上一次进度', async () => {
    go('')
    state.api.listTrainingJobs.mockResolvedValue({ items: [job] })
    state.api.getTrainingJob.mockRejectedValue(new ApiError({ status: 401, code: 'UNAUTHENTICATED', message: 'expired' }))
    render(<App />)
    const link = await screen.findByRole('link', { name: /图像分类/ })
    await waitFor(() => expect(document.title).toMatch(/运行中/))
    fireEvent.click(link)
    expect(await screen.findByText('会话已过期')).toBeVisible()
    expect(document.title).not.toMatch(/运行中/)
    expect(document.body).not.toHaveTextContent('train.py')
  })

  it.each([403, 404])('任务详情返回 %i 后，返回时不应先展示先前缓存的目录和脚本', async status => {
    go('')
    state.api.listTrainingJobs.mockResolvedValueOnce({ items: [job] }).mockImplementation(() => new Promise(() => {}))
    state.api.getTrainingJob.mockRejectedValue(new ApiError({ status, code: 'ACCESS_DENIED', message: 'denied' }))
    render(<App />)
    fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'epochs' } })
    fireEvent.click(screen.getByRole('link', { name: /图像分类/ }))
    fireEvent.click(await screen.findByRole('link', { name: '返回 GPU 任务' }))
    await waitFor(() => expect(state.api.listTrainingJobs).toHaveBeenCalledTimes(2))
    expect(screen.queryByRole('link', { name: /图像分类/ })).toBeNull()
    expect(screen.queryByRole('link', { name: '查看当前任务' })).toBeNull()
    expect(document.title).not.toMatch(/运行中/)
    expect(document.body).not.toHaveTextContent('train.py')
  })

  it('无权查看的旧任务消失，同时进行的另一项训练仍然显示进度', async () => {
    go('')
    state.api.listTrainingJobs.mockResolvedValue({ items: [job, older] })
    state.api.getTrainingJob.mockRejectedValue(new ApiError({ status: 404, code: 'NOT_FOUND', message: 'not available' }))
    render(<App />)
    const link = await screen.findByRole('link', { name: /previous/ })
    await waitFor(() => expect(document.title).toMatch(/运行中/))
    fireEvent.click(link)
    await screen.findByRole('link', { name: '返回 GPU 任务' })
    expect(document.title).toMatch(/运行中/)
    expect(document.body).not.toHaveTextContent('previous')
  })

  it('详情暂时离线，返回历史保留已经加载的目录及搜索', async () => {
    go('')
    state.api.listTrainingJobs.mockResolvedValueOnce({ items: [done] }).mockImplementation(() => new Promise(() => {}))
    state.api.getTrainingJob.mockRejectedValue(new ApiError({ status: 503, code: 'UNAVAILABLE', message: 'later' }))
    render(<App />)
    fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'epochs' } })
    fireEvent.click(screen.getByRole('link', { name: /图像分类/ }))
    await screen.findByRole('button', { name: '重试' })
    fireEvent.click(screen.getByRole('link', { name: '返回 GPU 任务' }))
    expect(await screen.findByRole('searchbox')).toHaveValue('epochs')
    expect(screen.getByRole('link', { name: /图像分类/ })).toHaveTextContent(spec.project)
  })

  it('查早期记录时账号失去权限，已加载的记录和操作一同移除', async () => {
    go('')
    state.api.listTrainingJobs.mockResolvedValueOnce({ items: [done], next_cursor: 'A' })
      .mockRejectedValue(new ApiError({ status: 403, code: 'ACCESS_DENIED', message: 'denied' }))
    render(<App />)
    expect(await screen.findByRole('link', { name: /图像分类/ })).toBeVisible()
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'train.py' } })
    await screen.findByRole('alert')
    expect(screen.queryByRole('link', { name: /图像分类/ })).toBeNull()
    expect(screen.queryByRole('searchbox')).toBeNull()
    expect(document.querySelector('.task-result-link')).toBeNull()
  })

  it('最近任务只有主动选择才替换草稿，保留参数且不提交', async () => {
    state.api.listTrainingJobs.mockResolvedValue({ items: [done] })
    render(<App />)
    const project = await screen.findByLabelText('项目目录')
    fireEvent.change(project, { target: { value: 'new-project' } })
    fireEvent.click(await screen.findByRole('button', { name: '复用参数' }))
    expect(project).toHaveValue('new-project')
    fireEvent.click(screen.getByText('填入'))
    expect(project).toHaveValue(spec.project)
    expect(screen.getByLabelText('运行命令')).toHaveValue(showCommand(spec))
    expect(screen.getByLabelText('只读数据目录')).toHaveValue(spec.input)
    expect(screen.getByRole('checkbox')).toBeChecked()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })
  it('申请显卡保留当前表单，只显示自己可用的公共目录', async () => {
    state.api.getMe.mockResolvedValue({ ...meBasic, grants: [], csrf_token: 'qa' })
    state.api.getStorageAccess = vi.fn().mockResolvedValue({ exchange_bytes: 0, models: true, datasets: false })
    render(<App />)
    expect(await screen.findByText('/models')).toBeVisible()
    expect(screen.queryByText('/datasets')).toBeNull()
    expect(await screen.findByRole('link', { name: '申请 GPU' })).toHaveAttribute('target', '_blank')
  })
  it('只有本人的已有连接才能打开固定结果目录', async () => {
    go('/' + task)
    const mine = { ...workspaces.items[0], owner_id: me.subject.coder_user_id }
    const foreign = { ...mine, owner_id: 'unrelated', id: 'other-workspace' }
    state.api.listMyWorkspaces = vi.fn().mockResolvedValue({ items: [foreign, { ...mine, id: 'off', status: 'stopped' }, mine] })
    state.api.getWorkspaceConnections = vi.fn().mockResolvedValue(connections)
    state.api.getTrainingJob.mockResolvedValue(done)
    render(<App />)
    expect(await screen.findByRole('link', { name: '在 JupyterLab 打开' })).toHaveAttribute('href',
      connections.items[1].href+'lab/tree/LabRuns/'+task+'/project')
    expect(state.api.getWorkspaceConnections).toHaveBeenCalledWith(mine.id)
    expect(state.api.getWorkspaceConnections).toHaveBeenCalledTimes(1)
    expect(state.api.submitTraining).not.toHaveBeenCalled()
  })
  it('只接受已校验的 JupyterLab 根目录', () => {
    const url = 'https://coder.example.invalid/@student/demo.workspace/apps/jupyterlab/'
    expect(outputHref(url, DEMO_LINK_POLICY, task)).toBe(url + 'lab/tree/LabRuns/'+task+'/project')
    for (const candidate of [url + '?extra=foo', url + '#test', url.replace('jupyterlab','other'),
      'https://other.apps.example.invalid/', 'https://jupyterlab--demo.unrelated.invalid/']) {
      expect(outputHref(candidate, DEMO_LINK_POLICY, task)).toBeNull()
    }
    expect(outputHref(url, DEMO_LINK_POLICY, 'other')).toBeNull()
    expect(outputHref(url, null, task)).toBeNull()
  })
})
