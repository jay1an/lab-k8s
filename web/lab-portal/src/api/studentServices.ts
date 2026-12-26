import { readCatalog, maxAdvisors, supportedChoice, type StudentCatalog } from './studentCatalog'
import type { CreatedMember } from './members'

export interface StudentOptions {
  gpus: number
  training?: 'single' | 'approval'
  exchange: boolean
  projects: boolean
  advisors: string[]
}

type Observed = Omit<StudentOptions, 'gpus' | 'training'> & { training: boolean }
export interface Advisor {
  key: string
  username: string
  display_name: string
}

export type StudentChange = { username: string; revision: number } & (
  | { action: 'save'; settings: StudentOptions }
  | { action: 'graduate'; confirm: string }
  | { action: 'retry' }
)

const stages = ['queued','portal','disk','cloud','teacher','ready','blocked','retry','checking','retiring','graduated'] as const
export interface StudentService {
  id: string
  revision: number
  username: string
  coder_user_id?: string
  stage: typeof stages[number]
  issue?: string
  retirement?: 'checking' | 'retiring' | 'graduated'
  completed_at?: string
  compute: boolean
  busy: boolean
  storage_busy: boolean
  settings: StudentOptions
  observed: Observed
}

export interface Services {
  catalog: StudentCatalog
  advisors_available: boolean
  advisors: Advisor[]
  students: StudentService[]
}

export const emptyOptions = (): StudentOptions => ({ gpus: 0, exchange: false, projects: false, advisors: [] })

export function gpuLabel(settings: StudentOptions) {
  if (settings.training === 'single') return '单卡训练'
  if (settings.training === 'approval') return '训练按次申请'
  return settings.gpus ? 'T4 × ' + settings.gpus : 'GPU 按需申请'
}

export function reducesGPU(previous: StudentOptions, next: StudentOptions) {
  const old = supportedChoice(previous), current = supportedChoice(next)
  if (!old || !current) return true
  if (next.gpus !== previous.gpus) return next.gpus < previous.gpus
  return (!!previous.training && !next.training) ||
    (current.standard_cards ?? 0) < (old.standard_cards ?? 0) ||
    (current.max_minutes ?? 0) < (old.max_minutes ?? 0)
}

export function sameOptions(a = emptyOptions(), b = emptyOptions()) {
  return a.gpus === b.gpus && a.training === b.training && a.exchange === b.exchange && a.projects === b.projects &&
    a.advisors.length === b.advisors.length && a.advisors.every(key => b.advisors.includes(key))
}

const invalid = () => new Error('学生权限信息不完整，请刷新')
const validKey = (key: unknown) => typeof key === 'string' && /^[0-9a-f]{64}$/.test(key)

function common(raw: StudentOptions | Observed) {
  const keys = raw?.advisors === undefined ? [] : raw.advisors
  if (!raw || typeof raw.exchange !== 'boolean' || typeof raw.projects !== 'boolean'
    || !Array.isArray(keys) || keys.length > maxAdvisors || !keys.every(validKey) || new Set(keys).size !== keys.length) throw invalid()
  return { exchange: raw.exchange, projects: raw.projects, advisors: keys }
}

export function readOptions(raw: StudentOptions): StudentOptions {
  if (!supportedChoice(raw)) throw invalid()
  return { ...common(raw), gpus: raw.gpus, ...(raw.training ? { training:raw.training } : {}) }
}

export function readServices(raw: Services, members: CreatedMember[]): Services {
  if (!raw || typeof raw.advisors_available !== 'boolean' || !Array.isArray(raw.students) ||
    !Array.isArray(raw.advisors) || new Set(raw.advisors.map(a=>a?.key)).size !== raw.advisors.length) throw invalid()
  const advisors = raw.advisors.map(a=>{
    if (!validKey(a.key) || typeof a.display_name !== 'string' || typeof a.username !== 'string') throw invalid()
    return {key: a.key, username: a.username, display_name: a.display_name}
  })
  const accounts = new Map(members.map(m=>[m.request_id,m]))
  const students = raw.students.map(s=>{
    const member = accounts.get(s?.id)
    if (!member || member.role !== 'student' || member.username !== s.username ||
      member.coder_user_id !== s.coder_user_id || member.stage === 'incomplete' ||
      !Number.isSafeInteger(s.revision) || s.revision < 1 || !stages.includes(s.stage) ||
      typeof s.busy !== 'boolean' || typeof s.storage_busy !== 'boolean' || typeof s.compute !== 'boolean' || typeof s.observed?.training !== 'boolean'
      || (s.retirement && !['checking','retiring','graduated'].includes(s.retirement))
      || (s.stage==='graduated') !== (s.retirement==='graduated')) throw invalid()
    accounts.delete(s.id)
    return {...s, settings: readOptions(s.settings), observed:{...common(s.observed),training:s.observed.training}}
  })
  return { advisors, students, advisors_available:raw.advisors_available, catalog:readCatalog(raw.catalog) }
}
