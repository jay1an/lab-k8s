import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import type { TrainingJob } from '../api/training'
import { initialDraft, trainingSpec } from '../lib/trainingInput'
import meBasic from '../fixtures/me/me-basic.json'

const state = vi.hoisted(() => ({ api: null as any }))
vi.mock('../api', async () => {
  const actual = await vi.importActual<typeof import('../api')>('../api')
  return {
    ...actual,
    createPortalApi: vi.fn(async () => state.api),
    readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
  }
})
const user = meBasic.subject.username
const task = '11223344-5566-4789-a012-345678901234'
const spec = trainingSpec(
  {
    ...initialDraft,
    project: 'projects/图像分类',
    command: 'python train.py --epochs 3 --name "a b"',
    input: 'images',
    requirements: true,
  },
  user,
)
const job: TrainingJob = {
  id: task,
  spec,
  status: 'running',
  created_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
  log_tail: 'loss=0.1\n<img src="custom">',
  output: 'LabRuns/' + task,
}
const caps = { enabled: true, max_minutes: 1440, max_active: 1, gpu_count: 1, gpu_type: 'tesla-t4-16gb' }
const me = {
  ...meBasic,
  usage: { ...meBasic.usage, limits: { ...meBasic.usage.limits, gpu_standard: 1 } },
  csrf_token: 'qa',
}
const go = (path: string) => window.history.replaceState({}, '', '/lab/training' + path)

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
beforeEach(() => {
  go('/new')
  state.api = {
    getMe: vi.fn(async () => me),
    setCsrfToken: vi.fn(),
    trainingCapabilities: vi.fn(async () => caps),
    listTrainingJobs: vi.fn(async () => ({ items: [] })),
    getTrainingJob: vi.fn(async () => job),
    submitTraining: vi.fn(async () => job),
    cancelTraining: vi.fn(async () => ({ ...job, status: 'stopping' })),
  }
})

export { state, user, task, spec, job, caps, me, go }
