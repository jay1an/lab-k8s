import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { draftFor, initialDraft, prefilled, trainingSpec } from '../lib/trainingInput'
import { returnFolder } from '../lib/trainingPicker'
import meBasic from '../fixtures/me/me-basic.json'
import App from '../App'

const state = vi.hoisted(() => ({ api: null as any }))
vi.mock('../api', async () => ({
  ...await vi.importActual<typeof import('../api')>('../api'),
  createPortalApi: vi.fn(async () => state.api),
  readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
}))

const { username, coder_user_id: owner } = meBasic.subject
const project = { ...initialDraft, project: '项目', projectBase: 'exchange' as const, input: '项目/数据' }
const folder = { owner, path: '项目 A', script: '入口 文件.py', requirements: true }
const encode = (value: unknown) => '#train=' + btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(value))))
const setup = () => {
  state.api = {
    getMe: vi.fn(async () => ({ ...meBasic, usage: { ...meBasic.usage, limits: { ...meBasic.usage.limits, gpu_standard: 1 } }, csrf_token: 'test' })),
    setCsrfToken: vi.fn(), trainingCapabilities: vi.fn(async () => ({ enabled: true, max_minutes: 1440, max_active: 1,
      gpu_count: 1, gpu_type: 'tesla-t4-16gb', exchange: true })),
    getStorageAccess: vi.fn(async () => ({ exchange_bytes: 2 ** 30, datasets: true, models: true })),
    listTrainingJobs: vi.fn(async () => ({ items: [] })), getTrainingJob: vi.fn(), submitTraining: vi.fn(), cancelTraining: vi.fn(),
  }
}

describe('实验文件参数', () => {
  it('distinguishes identical directory names on different volumes, including on a second run', () => {
    const spec = trainingSpec({ ...project, command: 'python 数据/train.py' }, username)
    expect(spec).toMatchObject({ project_source: 'exchange', project: '项目', input: '项目/数据' })
    expect(spec).not.toHaveProperty('input_source')
    expect(draftFor(spec)).toMatchObject({ projectBase: 'exchange', inputBase: 'home', input: '项目/数据' })
    expect(trainingSpec(draftFor(spec), username)).toEqual(spec)
    expect(() => trainingSpec({ ...draftFor(spec), inputBase: 'exchange' }, username)).toThrow('只读数据')
    expect(trainingSpec({ ...initialDraft, project: '项目', inputBase: 'exchange', input: '/exchange/项目/数据' }, username))
      .toMatchObject({ input: '项目/数据', input_source: 'exchange' })
  })
  it('encodes a nested dataset on the same volume and round-trips through a terminal link', () => {
    const draft = { ...project, inputBase: 'project' as const, input: '数据' }
    const spec = trainingSpec(draft, username)
    expect(spec).toMatchObject({ project_source: 'exchange', input_source: 'exchange', input: '项目/数据' })
    expect(prefilled(encode(spec), username)).toEqual(draft)
    expect(trainingSpec({ ...draft, input: '' }, username)).not.toHaveProperty('input_source')
    for (const change of [{ input_source: 'home' }, { input: '' }, { project_source: '/tmp' }, { project: '~/x' }]) {
      expect(() => prefilled(encode({ ...spec, ...change }), username)).toThrow()
    }
  })
})

class Channel {
  static all = new Set<Channel>()
  static pickers() { return [...Channel.all].filter(c => c.name.startsWith('lab.training.picker.')) }
  onmessage?: (e: { data: unknown }) => void
  constructor(public name: string) { Channel.all.add(this) }
  close() { Channel.all.delete(this) }
  postMessage(data: unknown) {
    for (const c of Channel.all) {
      if (c !== this && c.name === this.name) c.onmessage?.({ data })
    }
  }
}

const opened = vi.fn()
const finish = vi.fn()
const formPath = '/lab/training/new'
function choose(kind: 'project' | 'input') {
  fireEvent.click(screen.getByRole('button', { name: kind === 'project' ? '从网盘选择项目目录' : '从网盘选择只读数据目录' }))
  const [url, target, rel] = opened.mock.calls.at(-1)!
  const entry = new URL(url)
  expect(target).toBe('_blank')
  expect(rel).toContain('noopener')
  expect(entry.origin + entry.pathname).toBe('https://cloud.lab.apple1ab.site/apps/user_oidc/login/1')
  const redirect = entry.searchParams.get('redirectUrl')!
  const targetUrl = new URL(redirect, entry.origin)
  const ticket = targetUrl.pathname.split('/').at(-1)!
  expect(targetUrl.origin).toBe(entry.origin)
  const drive = targetUrl.searchParams.get('drive')
  expect(['projects', 'exchange', 'datasets', 'models']).toContain(drive)
  const sources = targetUrl.searchParams.get('sources')!
  expect(sources.split(',')).toContain(drive)
  expect(sources).toMatch(/^(projects|exchange|datasets|models)(,(projects|exchange|datasets|models))*$/)
  if (kind === 'project') expect(sources).not.toMatch(/datasets|models/)
  expect(redirect).toBe('/apps/portal_link/pick/' + kind + '/' + ticket + '?drive=' + drive + '&picker=2&sources=' + sources)
  expect(url).not.toContain(owner)
  return { purpose: kind, ticket }
}

function respond(result: unknown) {
  const root = document.createElement('div')
  window.history.replaceState({}, '', formPath + '#picked=' + encodeURIComponent(JSON.stringify(result)))
  act(() => { expect(returnFolder(root)).toBe(true) })
  expect(location.hash).toBe('')
  return root
}

describe('网盘与门户间的选择', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', formPath)
    setup()
    vi.stubGlobal('BroadcastChannel', Channel)
    vi.stubGlobal('open', opened.mockClear())
    vi.stubGlobal('close', finish.mockClear())
  })
  afterEach(() => {
    cleanup()
    Channel.all.clear()
    vi.unstubAllGlobals()
  })
  it('preserves arguments, leaves installation and submission to the user, and closes both channels', async () => {
    render(<App />)
    await screen.findByRole('button', { name: '从网盘选择项目目录' })
    fireEvent.change(screen.getByLabelText('运行命令'), { target: { value: 'python t.py --lr 0.01' } })
    respond({ ...choose('project'), ...folder })
    expect(screen.getByLabelText('项目目录')).toHaveValue('项目 A')
    expect(screen.getByLabelText('项目目录位置')).toHaveValue('exchange')
    expect(screen.getByLabelText('运行命令')).toHaveValue('python "入口 文件.py" --lr 0.01')
    expect(screen.getByRole('checkbox', { name: /安装项目/ })).not.toBeChecked()
    respond({ ...choose('input'), ...folder, path: '项目 A/图像', script: '', requirements: false })
    expect(screen.getByLabelText('数据目录位置')).toHaveValue('project')
    expect(screen.getByLabelText('只读数据目录')).toHaveValue('图像')
    expect(screen.getByText('/exchange/项目 A/图像')).toBeVisible()
    expect(Channel.pickers()).toHaveLength(0)
    expect(finish).toHaveBeenCalledTimes(2)
    expect(state.api.submitTraining).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '提交任务' }))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledWith(expect.objectContaining({
      project_source: 'exchange', project: '项目 A', input_source: 'exchange', input: '项目 A/图像',
      script: '入口 文件.py', requirements: false, args: ['--lr', '0.01'],
    }), expect.any(String)))
  })
  it('opens projects without a second disk and rejects an unavailable exchange selection', async () => {
    state.api.getStorageAccess.mockResolvedValue({exchange_bytes: 0, projects: true, cloud_exchange: false, models: false, datasets: true})
    render(<App />)
    await screen.findByRole('button', { name: '从网盘选择项目目录' })
    expect(screen.queryByLabelText('项目目录位置')).toBeNull()
    expect(screen.queryByRole('option', { name: '我的实验文件' })).toBeNull()
    respond({ ...choose('project'), ...folder })
    expect(screen.getByText('目录权限已变更，请重新选择。')).toBeVisible()
    respond({ ...choose('project'), ...folder, source: 'projects' })
    expect(screen.getByLabelText('项目目录')).toHaveValue('projects/项目 A')
    expect(screen.getByText('已找到')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: '提交任务' }))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalled())
    expect(state.api.submitTraining.mock.calls[0][0]).toMatchObject({project: 'projects/项目 A'})
    expect(state.api.submitTraining.mock.calls[0][0]).not.toHaveProperty('project_source')
  })
  it('maps projects and nested input to Home, and never sends a Cloud identifier as a path', async () => {
    render(<App />)
    await screen.findByRole('button', { name: '从网盘选择项目目录' })
    const picked = choose('project')
    expect(new URL(opened.mock.calls.at(-1)![0]).searchParams.get('redirectUrl')).toContain('?drive=projects')
    respond({ ...picked, ...folder, source: 'projects' })
    expect(screen.getByLabelText('项目目录')).toHaveValue('projects/项目 A')
    expect(screen.getByLabelText('项目目录位置')).toHaveValue('home')
    expect(screen.getByText('已找到')).toBeVisible()
    respond({ ...choose('input'), ...folder, source: 'projects', path: '项目 A/训练集', script: '', requirements: false })
    expect(screen.getByLabelText('数据目录位置')).toHaveValue('project')
    expect(screen.getByLabelText('只读数据目录')).toHaveValue('训练集')
    expect(screen.getByText('~/projects/项目 A/训练集')).toBeVisible()
    expect(state.api.submitTraining).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '提交任务' }))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledTimes(1))
    const payload = state.api.submitTraining.mock.calls[0][0]
    expect(payload).toMatchObject({ project: 'projects/项目 A', input: 'projects/项目 A/训练集', script: '入口 文件.py' })
    expect(payload).not.toHaveProperty('project_source')
    expect(payload).not.toHaveProperty('input_source')
    expect(JSON.stringify(payload)).not.toContain(owner)
  })

  it('keeps a folder from a different disk separate and refuses unknown sources or paths that exceed the Home limit', async () => {
    render(<App />)
    await screen.findByRole('button', { name: '从网盘选择项目目录' })
    const ticket = choose('project')
    respond({ ...ticket, ...folder, source: 'runs' })
    respond({ ...ticket, ...folder, source: 'projects', path: 'a/'.repeat(11) + 'b' })
    respond({ ...ticket, ...folder, source: 'projects', path: 'a'.repeat(155) + '/' + 'b'.repeat(155) + '/' + 'z'.repeat(65) })
    expect(screen.getByLabelText('项目目录')).toHaveValue('')
    respond({ ...ticket, ...folder, source: 'projects' })
    respond({ ...choose('input'), ...folder, path: 'projects/项目 A/数据集', script: '', requirements: false })
    expect(screen.getByLabelText('数据目录位置')).toHaveValue('exchange')
    expect(screen.getByLabelText('只读数据目录')).toHaveValue('projects/项目 A/数据集')
    fireEvent.change(screen.getByLabelText('项目目录'), { target: { value: '/我的项目/手工输入' } })
    expect(screen.getByLabelText('项目目录')).toHaveValue('projects/手工输入')
    expect(screen.getByLabelText('项目目录位置')).toHaveValue('home')
  })

  it.each(['plain', 'prefilled'])('preserves resource edits while selecting a folder from a %s draft', async mode => {
    if (mode === 'prefilled') window.history.replaceState({}, '', formPath + encode(trainingSpec(project, username)))
    render(<App />)
    await screen.findByRole('button', { name: '从网盘选择项目目录' })
    const projectChoice = choose('project')
    fireEvent.change(screen.getByLabelText('最长运行时间（分钟）'), { target: { value: '43' } })
    respond({ ...projectChoice, ...folder })
    expect(screen.getByLabelText('最长运行时间（分钟）')).toHaveValue(43)
    expect(screen.getByLabelText('项目目录')).toHaveValue('项目 A')
  })
  it('rejects a stale tab, an invalid path, an account switch and a cancellation without changing a draft', async () => {
    render(<App />)
    await screen.findByRole('button', { name: '从网盘选择项目目录' })
    const first = choose('project')
    fireEvent.change(screen.getByLabelText('项目目录'), { target: { value: 'demo' } })
    expect(Channel.pickers()).toHaveLength(0)
    respond({ ...first, ...folder })
    const second = choose('project')
    respond({ ...second, ...folder, path: '../wrong' })
    respond({ ...second, ...folder, owner: '22222222-2222-4222-8222-222222222222' })
    expect(screen.getByText(/登录的账号不同/)).toBeVisible()
    respond(choose('project'))
    expect(screen.getByLabelText('项目目录')).toHaveValue('demo')
    expect(state.api.submitTraining).not.toHaveBeenCalled()
    expect(finish).toHaveBeenCalledTimes(2)
  })
  it('prevents silent fallback to Home if exchange access has disappeared since the last run', async () => {
    state.api.getStorageAccess.mockResolvedValue({ exchange_bytes: 0, datasets: true, models: false })
    window.history.replaceState({}, '', formPath + encode(trainingSpec(project, username)))
    render(<App />)
    expect(await screen.findByText(/暂时无法使用/)).toBeVisible()
    expect(screen.queryByText('从网盘选')).toBeNull()
    expect(screen.getByLabelText('项目目录位置')).toHaveValue('exchange')
    expect(screen.getByRole('button', { name: '提交任务' })).toBeDisabled()
  })
  const modern = { ...folder, version: 2, single: false, data: true, source: 'projects', path: 'demo', script: 'src/fit.py' }
  const openForm = async () => {
    render(<App />)
    await screen.findByRole('button', { name: '从网盘选择项目目录' })
  }
  it('accepts nested entry points, fixes a partial command and submits an explicit NAS input', async () => {
    state.api.getStorageAccess.mockResolvedValue({ projects: true, exchange_bytes: 0, datasets: true, models: false })
    await openForm()
    fireEvent.change(screen.getByLabelText('运行命令'), {target:{value:'python '}})
    respond({ ...choose('project'), ...modern })
    expect(screen.getByLabelText('项目目录')).toHaveValue('projects/demo')
    expect(screen.getByLabelText('运行命令')).toHaveValue('python src/fit.py')
    expect(screen.getByText('已找到')).toBeVisible()
    expect(screen.getByLabelText('只读数据目录')).toHaveValue('')
    fireEvent.click(screen.getByRole('button', {name:'使用项目中的 data 目录'}))
    expect(screen.getByText('~/projects/demo/data')).toBeVisible()
    respond({ ...choose('input'), ...modern, source:'datasets', path:'实验/猫和狗', script:'', requirements:false, data:false })
    const redirect = new URL(opened.mock.calls.at(-1)![0]).searchParams.get('redirectUrl')!
    expect(redirect).toContain('sources=projects,datasets')
    expect(redirect).not.toContain('models')
    expect(screen.getByText('/datasets/实验/猫和狗')).toBeVisible()
    fireEvent.click(screen.getByRole('button', {name:'提交任务'}))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledWith(expect.objectContaining({
      project:'projects/demo', script:'src/fit.py', input_source:'datasets', input:'实验/猫和狗', requirements:false,
    }),expect.any(String)))
  })
  it('does not carry previous arguments, dependencies or relative input into a new folder or disk', async () => {
    await openForm()
    respond({ ...choose('project'), ...modern })
    fireEvent.change(screen.getByLabelText('运行命令'), {target:{value:'python src/fit.py --epochs 3'}})
    fireEvent.click(screen.getByRole('checkbox',{name:/安装项目/}))
    fireEvent.click(screen.getByRole('button',{name:'使用项目中的 data 目录'}))
    respond({ ...choose('project'), ...modern, source:'exchange', path:'multi', script:'', requirements:false, data:false })
    expect(screen.getByLabelText('运行命令')).toHaveValue('')
    expect(screen.getByRole('checkbox',{name:/安装项目/})).not.toBeChecked()
    expect(screen.getByText('~/projects/demo/data')).toBeVisible()
    expect(screen.getByRole('button',{name:'提交任务'})).toBeDisabled()
    fireEvent.click(screen.getByRole('button',{name:'保留原目录'}))
    fireEvent.change(screen.getByLabelText('运行命令'), {target:{value:'python second.py'}})
    fireEvent.click(screen.getByRole('button', {name:'提交任务'}))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledTimes(1))
    const body = state.api.submitTraining.mock.calls[0][0]
    expect(body).toMatchObject({project:'multi',project_source:'exchange',script:'second.py',args:[],input:'projects/demo/data',requirements:false})
    expect(body).not.toHaveProperty('input_source')
  })
  it('does not submit train.py by default when the picker could not infer an entry point', async () => {
    await openForm()
    respond({ ...choose('project'), ...modern, path:'multiple', script:'', data:false })
    expect(screen.getByLabelText('运行命令')).toHaveValue('')
    fireEvent.click(screen.getByRole('button', {name:'提交任务'}))
    expect(state.api.submitTraining).not.toHaveBeenCalled()
    respond({ ...choose('project'), ...modern, single:true, script:'train.py', path:'train.py', data:false, requirements:false })
    expect(screen.getByLabelText('单个脚本')).toHaveValue('projects/train.py')
    expect(screen.queryByRole('checkbox',{name:/安装项目/})).toBeNull()
    fireEvent.change(screen.getByLabelText('只读数据目录'), {target:{value:'/models/bert/base'}})
    expect(screen.getByLabelText('数据目录位置')).toHaveValue('models')
    fireEvent.click(screen.getByRole('button', {name:'提交任务'}))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledWith(expect.objectContaining({
      project:'projects/train.py',single_file:true,script:'train.py',input_source:'models',input:'bert/base',
    }),expect.any(String)))
  })
  it('round trips an explicitly selected library root, never a whole personal drive', () => {
    for (const source of ['datasets', 'models'] as const) {
      for (const input of ['/' + source, '/' + source + '/']) {
        const spec = trainingSpec({ ...project, input }, username)
        expect(spec).toMatchObject({input_source:source, input:'.'})
        const restored = draftFor(spec)
        expect(restored).toMatchObject({input:'/' + source, inputBase:source})
        expect(trainingSpec(restored, username)).toEqual(spec)
      }
    }
    for (const input of ['.', '../', '/exchange/', '~/', '/datasets/../models', '/datasets/.hidden', '/models/./other']) {
      expect(() => trainingSpec({ ...project, input }, username)).toThrow()
    }
  })

  it('preserves typed external inputs even for manual nested commands and fails closed after access changes', async () => {
    state.api.getStorageAccess.mockResolvedValue({exchange_bytes:0, projects:false, models:false, datasets:true})
    render(<App />)
    fireEvent.change(await screen.findByLabelText('项目目录'), {target:{value:'~/projects/手写'}})
    fireEvent.change(screen.getByLabelText('运行命令'), {target:{value:'python src/main.py --data /input'}})
    fireEvent.change(screen.getByLabelText('只读数据目录'), {target:{value:'/models/private'}})
    expect(screen.getByRole('button',{name:'提交任务'})).toBeDisabled()
    fireEvent.change(screen.getByLabelText('只读数据目录'), {target:{value:'/datasets/图像/train'}})
    fireEvent.click(screen.getByRole('button',{name:'提交任务'}))
    await waitFor(() => expect(state.api.submitTraining).toHaveBeenCalledWith(expect.objectContaining({
      project:'projects/手写',script:'src/main.py',args:['--data','/input'],input_source:'datasets',input:'图像/train',
    }),expect.any(String)))
  })
})
