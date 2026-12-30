import supported from '../../../../services/lab-policy/internal/model/student_access.json'
import type { MemberProfile } from './members'
import type { StudentOptions } from './studentServices'
import type { components } from './members-schema'

type Schema = components['schemas']

export type StudentCatalog = Schema['StudentCatalog']
type Choice = StudentCatalog['gpu_choices'][number]

const mismatch = () => new Error('可选权限已更新，请刷新成员列表')
export function key(choice: Pick<StudentOptions,'gpus' | 'training'>) {
  return choice.training ?? String(choice.gpus)
}

export function supportedChoice(value: Pick<StudentOptions,'gpus' | 'training'>) {
  return supported.gpu_choices.find(c => value && c.gpus === value.gpus && c.training === value.training)
}

export const maxAdvisors = supported.max_advisors

export function readCatalog(value?: StudentCatalog): StudentCatalog {
  // R79 predates job-only permissions. Never send those to an older server.
  if (value === undefined) return {
    max_advisors:maxAdvisors,
    gpu_choices:supported.gpu_choices.filter(c => !c.training).map(c => ({gpus:c.gpus})),
  }
  if (!value || !Number.isSafeInteger(value.max_advisors) || value.max_advisors < 1 ||
    value.max_advisors > maxAdvisors || !Array.isArray(value.gpu_choices)) throw mismatch()
  const profiles = new Set<string>(), choices = new Set<string>()
  const gpu_choices = value.gpu_choices.map(item => {
    const permitted = supportedChoice(item)
    if (!permitted || choices.has(key(item)) || permitted.standard_cards !== item.standard_cards ||
        permitted.max_minutes !== item.max_minutes) throw mismatch()
    choices.add(key(item))
    if (item.default_for !== undefined) {
      if (!['starter','research'].includes(item.default_for) || profiles.has(item.default_for)) throw mismatch()
      profiles.add(item.default_for)
    }
    return item
  })
  if (!choices.has('0') || profiles.size !== 2) throw mismatch()
  return { gpu_choices, max_advisors:value.max_advisors }
}

export function chooseGPU(choice: Pick<StudentOptions,'gpus' | 'training'>, current: StudentOptions): StudentOptions {
  const { exchange, projects, advisors } = current
  return { exchange, projects, advisors, gpus: choice.gpus, ...(choice.training ? { training:choice.training } : {}) }
}

export function planDefaults(catalog: StudentCatalog, plan: MemberProfile, current: StudentOptions) {
  return chooseGPU(catalog.gpu_choices.find(c => c.default_for === plan) ?? {gpus:0}, current)
}

// The entitlement is a whole-card limit in the standard pool. A matching
// model and node are selected at workspace creation or training dispatch.
export function choiceLabel(choice: Choice) {
  if (choice.training === 'approval') return '独立训练 · 按次申请'
  if (choice.training === 'single') {
    const minutes = choice.max_minutes!
    const duration = minutes % 60 ? minutes+' 分钟' : minutes / 60+' 小时'
    return '独立训练 · '+choice.standard_cards+' 张标准 GPU · '+duration
  }
  return choice.gpus ? '工作区与训练共用 '+choice.gpus+' 张标准 GPU' : '仅可申请 GPU 工作区'
}
