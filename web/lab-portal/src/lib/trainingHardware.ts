import type { HardwareRequest, TrainingCapabilities, TrainingJob, TrainingOption } from '../api/training'

type Choices = Pick<TrainingCapabilities, 'profiles' | 'launchers'>
const id = /^[a-z0-9][a-z0-9.+_-]{0,95}$/

// Only copy bounded hardware preferences from a previous task or terminal link.
// Assignment, image digest and host are output fields, never request fields.
export function preferences(d: HardwareRequest): HardwareRequest {
  const { gpu_count, gpu_type_id, gpu_tier, min_gpu_memory_gib, environment, launcher } = d
  if ((gpu_count !== undefined && (!Number.isInteger(gpu_count) || gpu_count < 1 || gpu_count > 8)) ||
      (gpu_tier !== undefined && gpu_tier !== 'standard' && gpu_tier !== 'premium') ||
      [gpu_type_id, environment].some(v => v !== undefined && (typeof v !== 'string' || !id.test(v))) ||
      (min_gpu_memory_gib !== undefined && (!Number.isInteger(min_gpu_memory_gib) || min_gpu_memory_gib < 0 || min_gpu_memory_gib > 1024)) ||
      (launcher !== undefined && launcher !== 'python' && !(launcher === 'torchrun' && (gpu_count ?? 1) > 1))) {
    throw Error('请检查显卡、张数和启动方式。')
  }
  return { gpu_count, gpu_type_id, gpu_tier, min_gpu_memory_gib, environment, launcher }
}

export function matchesGPU(p: TrainingOption, d: HardwareRequest) {
  return p.gpu_tier === (d.gpu_tier ?? 'standard') && (!d.environment || p.environment === d.environment) &&
    (!d.gpu_type_id || d.gpu_type_id === p.gpu_type_id) && p.max_cards >= (d.gpu_count ?? 1) &&
    p.visible_memory_mib >= (d.min_gpu_memory_gib ?? 0) * 1024
}

export function validProfile(p: TrainingOption) {
  return p && typeof p.gpu_type_id === 'string' && id.test(p.gpu_type_id) &&
    (p.gpu_tier === 'standard' || p.gpu_tier === 'premium') &&
    typeof p.environment === 'string' && id.test(p.environment) && typeof p.product === 'string' && !!p.product &&
    Number.isInteger(p.max_cards) && p.max_cards >= 1 && p.max_cards <= 8 &&
    Number.isInteger(p.visible_memory_mib) && p.visible_memory_mib > 0 &&
    [p.python, p.cuda, p.pytorch, p.cudnn, p.compute_capability].every(v => typeof v === 'string' && !!v)
}

// Auto is constrained to one environment and one allowance tier. The
// scheduler chooses a compatible model again when the task leaves the queue.
export function hardwareSelection(options: Choices, draft: HardwareRequest) {
  const { profiles, launchers } = options
  const catalog = Array.isArray(profiles) ? profiles.filter(validProfile) : []
  const tier = draft.gpu_tier ?? 'standard'
  const byTier = catalog.filter(p => p.gpu_tier === tier)
  const environment = draft.environment ?? byTier[0]?.environment
  const models = byTier.filter(p => p.environment === environment)
  const selected = models.find(p => p.gpu_type_id === draft.gpu_type_id)
  const choices = draft.gpu_type_id ? selected ? [selected] : [] : models
  const compatible = choices.filter(p => matchesGPU(p, draft))
  const count = draft.gpu_count ?? 1
  const maxCards = Math.max(1, ...choices.map(p => p.max_cards))
  const maxMemory = Math.max(0, ...choices.map(p => Math.floor(p.visible_memory_mib / 1024)))
  const sample = compatible.find(p => (p.max_free_on_node ?? 0) >= count) ?? compatible[0] ?? choices[0]
  const legacy = profiles === undefined
  const wantsHardware = Object.values(preferences(draft)).some(v => v !== undefined)
  const ddp = launchers?.includes('torchrun') === true
  let issue = ''
  if (legacy && wantsHardware) issue = '选卡功能暂不可用，请稍后重试。'
  if (!legacy && !compatible.length) issue = '没有匹配的单机配置，请调整显卡型号、张数或显存。'
  if (draft.launcher === 'torchrun' && !ddp) issue = '当前环境暂不支持 torchrun。'
  const unavailable = issue
  if (!issue && count > 1 && !draft.launcher) issue = '请选择多卡启动方式。'
  const request: HardwareRequest = legacy ? {} : {
    gpu_count: count, gpu_tier: tier, environment, launcher: draft.launcher ?? 'python',
    ...(draft.gpu_type_id ? { gpu_type_id: draft.gpu_type_id } : {}),
    ...(draft.min_gpu_memory_gib ? { min_gpu_memory_gib: draft.min_gpu_memory_gib } : {}),
  }
  return { catalog, models, compatible, sample, selected, maxCards, maxMemory, count, ddp, legacy, unavailable, issue, request }
}

export function availability(options: TrainingOption[], count: number) {
  if (!options.length) return ''
  const known = options.filter(p => Number.isInteger(p.available) && Number.isInteger(p.max_free_on_node))
  if (known.some(p => p.max_free_on_node! >= count)) {
    return count > 1 ? '同机可用 ' + count + ' 张' : '空闲 ' + known.reduce((n, p) => n + p.available!, 0) + ' 张'
  }
  if (known.length < options.length) return '空闲情况待更新'
  return count > 1 ? '等待同机 ' + count + ' 张' : '暂无空闲，提交后排队'
}

export function jobGPU(job: TrainingJob) {
  const { spec, placement } = job
  const model = placement?.product ?? (spec.gpu_type_id === 'tesla-t4-16gb' || !spec.gpu_count ? 'Tesla T4' :
    spec.gpu_type_id ?? '自动选择')
  return model + ' × ' + (spec.gpu_count ?? 1)
}
