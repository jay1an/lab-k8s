import { StrictMode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import meBasic from '../fixtures/me/me-basic.json'
import { readTrainingEntry, rememberTrainingEntry, clearTrainingEntry } from '../lib/trainingEntry'
import { draftFor } from '../lib/trainingInput'
import { SignInPage } from '../pages/SignInPage'

const username = meBasic.subject.username
const spec = {
  project: 'projects/图像分类', script: 'train.py', args: ['--epochs', '20', '--name', '实验 A'],
  input: '样本/images', requirements: true, cpu: 1, memory_gib: 2, minutes: 30,
}
const slot = 'lab-portal.training-entry'
const id = '3ce1f142-f1f4-49d8-89e6-a0431384f181'
const hash = (value: unknown) => '#train=' + btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(value))))
  .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
const control = vi.hoisted(() => ({ enabled: true, submit: vi.fn() }))
vi.mock('../api', async () => {
  const actual = await vi.importActual<typeof import('../api')>('../api')
  return { ...actual, createPortalApi: async () => ({
    setCsrfToken: vi.fn(),
    getMe: async () => ({
      ...meBasic, usage: { ...meBasic.usage, limits: { ...meBasic.usage.limits, gpu_standard: 1 } }, csrf_token: 'qa',
    }),
    trainingCapabilities: async () => ({
      enabled: control.enabled, max_minutes: 1440, max_active: 1, gpu_count: 1, gpu_type: 'tesla-t4-16gb',
    }),
    listTrainingJobs: async () => ({ items: [] }), submitTraining: control.submit,
    getTrainingJob: vi.fn(), cancelTraining: vi.fn(),
  }), readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }) }
})

beforeEach(() => {
  control.enabled = true
  control.submit.mockClear()
  window.history.replaceState({}, '', '/lab/training/new?draft=' + id)
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.useRealTimers()
  clearTrainingEntry()
  expect(control.submit).not.toHaveBeenCalled()
})

describe('登录返回的训练参数', () => {
  it('点击登录才在本标签页保存校验过的字段，跳转只带随机编号', () => {
    const start = '/training/new' + hash({ ...spec, extra: 'discard-me' })
    render(<StrictMode><MemoryRouter initialEntries={[start]}>
      <div onClick={e => e.preventDefault()}><SignInPage expired={false} /></div>
    </MemoryRouter></StrictMode>)
    expect(screen.queryByText('会话已过期')).toBeNull()
    const login = screen.getByRole('link', { name: '实验室账号登录' })
    expect(sessionStorage.getItem(slot)).toBeNull()
    fireEvent.click(login)
    const url = new URL(login.getAttribute('href')!, 'https://coder.test')
    expect(url.pathname).toBe('/api/v2/users/oidc/callback')
    const next = url.searchParams.get('redirect')!
    expect(next).toMatch(/^\/lab\/training\/new\?draft=[a-f0-9-]{36}$/)
    expect([...url.searchParams.keys()]).toEqual(['redirect'])
    expect(url.hash).toBe('')
    const key = next.split('=')[1]
    expect(readTrainingEntry(key, username)).toEqual(draftFor(spec))
    const saved = JSON.parse(sessionStorage.getItem(slot)!)
    expect(atob(saved.hash.slice(7))).not.toMatch(/extra|discard-me/)
    expect(localStorage.getItem(slot)).toBeNull()
  })

  it('真正失效后不在下次登录时传递原来的任务', () => {
    rememberTrainingEntry(id, hash(spec))
    render(<MemoryRouter initialEntries={['/training/new' + hash(spec)]}>
      <div onClick={e => e.preventDefault()}><SignInPage expired /></div>
    </MemoryRouter>)
    expect(screen.getByRole('status')).toHaveTextContent('会话已过期')
    fireEvent.click(screen.getByRole('link', { name: '实验室账号登录' }))
    expect(sessionStorage.getItem(slot)).toBeNull()
  })

  it('拒绝过期、错误编号、损坏内容、无效路径或含凭据选项的参数', () => {
    vi.useFakeTimers()
    const t = Date.now()
    rememberTrainingEntry(id, hash(spec))
    expect(readTrainingEntry(id.replace('3ce1', 'ffff'), username)).toBeNull()
    vi.setSystemTime(t - 500)
    expect(readTrainingEntry(id, username)).toBeNull()
    vi.setSystemTime(t + 600001)
    expect(readTrainingEntry(id, username)).toBeNull()
    sessionStorage.setItem(slot, '{')
    expect(readTrainingEntry(id, username)).toBeNull()
    for (const input of ['#train=.', hash({ ...spec, project: '../other' }),
      hash({ ...spec, args: ['--api-key', 'example'] }), hash({ ...spec, minutes: 0 })]) {
      rememberTrainingEntry(id, input)
      expect(sessionStorage.getItem(slot)).toBeNull()
    }
    rememberTrainingEntry('bad', hash(spec))
    expect(sessionStorage.getItem(slot)).toBeNull()
  })

  it('登录返回后只预填一次，刷新后不复用，也不发起训练', async () => {
    rememberTrainingEntry(id, hash(spec))
    const first = render(<StrictMode><App /></StrictMode>)
    expect(await screen.findByLabelText('项目目录')).toHaveValue(spec.project)
    expect(screen.getByLabelText('运行命令')).toHaveValue(draftFor(spec).command)
    expect(screen.getByLabelText('只读数据目录')).toHaveValue(spec.input)
    expect(screen.getByRole('button', { name: '提交任务' })).toBeInTheDocument()
    expect(sessionStorage.getItem(slot)).toBeNull()
    first.unmount()
    render(<App />)
    expect(await screen.findByLabelText('项目目录')).toHaveValue('')
    expect(screen.getByText(/未能恢复训练参数/)).toBeInTheDocument()
  })

  it('未开通的账号不会读出内容，也不留给下个账号', async () => {
    rememberTrainingEntry(id, hash(spec))
    control.enabled = false
    render(<App />)
    expect(await screen.findByText('当前账号未开通 GPU 任务')).toBeInTheDocument()
    expect(screen.queryByLabelText('项目目录')).toBeNull()
    await waitFor(() => expect(sessionStorage.getItem(slot)).toBeNull())
  })

  it('浏览器禁用临时存储时仍可手动填表', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked') })
    rememberTrainingEntry(id, hash(spec))
    render(<App />)
    expect(await screen.findByText(/未能恢复训练参数/)).toBeInTheDocument()
    const project = screen.getByLabelText('项目目录')
    fireEvent.change(project, { target: { value: spec.project } })
    expect(project).toHaveValue(spec.project)
  })
})
