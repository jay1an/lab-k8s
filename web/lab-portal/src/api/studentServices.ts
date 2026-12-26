import { readCatalog, maxAdvisors, supportedChoice, choiceLabel } from './studentCatalog'
import type { CreatedMember } from './members'
import type { components } from './members-schema'

type Schema = components['schemas']

export type StudentOptions = Schema['StudentOptions']
export type Advisor = Schema['Advisor']
export type StudentChange = Schema['StudentChange']

// Responses may omit empty advisor lists. Views and writes always have arrays.
type Observed = Schema['Observed'] & { advisors: string[] }
export type StudentService = Schema['StudentService'] & {
  settings: StudentOptions
  observed: Observed
}
export type Services = Omit<Schema['Services'], 'students'> & { students: StudentService[] }

const stages = ['queued','portal','disk','cloud','teacher','ready','blocked','retry','checking','retiring','graduated'] as const

export const emptyOptions = (): StudentOptions => ({ gpus: 0, exchange: false, projects: false, advisors: [] })

export function gpuLabel(settings: StudentOptions) {
  const choice = supportedChoice(settings)
  if (!choice) return '权限待确认'
  return choiceLabel({ ...settings, standard_cards: choice.standard_cards, max_minutes: choice.max_minutes })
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

function common(raw: Schema['StudentSettings'] | Schema['Observed']) {
  const keys = raw?.advisors === undefined ? [] : raw.advisors
  if (!raw || typeof raw.exchange !== 'boolean' || typeof raw.projects !== 'boolean'
    || !Array.isArray(keys) || keys.length > maxAdvisors || !keys.every(validKey) || new Set(keys).size !== keys.length) throw invalid()
  return { exchange: raw.exchange, projects: raw.projects, advisors: keys }
}

export function readOptions(raw: Schema['StudentSettings']): StudentOptions {
  if (!supportedChoice(raw)) throw invalid()
  return { ...common(raw), gpus: raw.gpus, ...(raw.training ? { training:raw.training } : {}) }
}

type Activity = NonNullable<StudentService['activity']>
const trainingActivity: Record<NonNullable<Activity['training']>,string> = {
  submitted: '训练已提交', preparing: '训练准备中', queued: '训练排队中',
  starting: '训练启动中', running: '训练运行中', stopping: '训练停止中',
}

function validActivity(activity: Activity | undefined, busy: boolean) {
  // During rollout an older server may only expose the combined busy flag.
  if (activity === undefined) return true
  return !!activity && typeof activity.workspace === 'boolean' && typeof activity.gpu_held === 'boolean'
    && (activity.training === undefined || (typeof activity.training === 'string' && Object.hasOwn(trainingActivity, activity.training)))
    && busy === !!(activity.workspace || activity.training || activity.gpu_held)
}

export function activityLabel(plan: Pick<StudentService,'busy' | 'activity'>) {
  const { activity, busy } = plan
  if (!busy) return ''
  if (!activity) return '工作区或训练任务尚未结束'
  const current = []
  if (activity.workspace) current.push('工作区占用中')
  if (activity.training) current.push(trainingActivity[activity.training])
  return current.join(' · ') || 'GPU 额度尚未释放'
}

export function readServices(raw: Schema['Services'], members: CreatedMember[]): Services {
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
      || !validActivity(s.activity, s.busy)
      || (s.retirement && !['checking','retiring','graduated'].includes(s.retirement))
      || (s.stage==='graduated') !== (s.retirement==='graduated')) throw invalid()
    accounts.delete(s.id)
    return {...s, settings: readOptions(s.settings), observed:{...common(s.observed),training:s.observed.training}}
  })
  return { advisors, students, advisors_available:raw.advisors_available, catalog:readCatalog(raw.catalog) }
}
