import type { HardwareRequest, TrainingCapabilities, TrainingJob, TrainingOption, TrainingSpec } from '../api/training'

type Resources = Pick<TrainingSpec, 'cpu' | 'memory_gib'>
type Choices = Pick<TrainingCapabilities, 'profiles' | 'launchers'>
const id = /^[a-z0-9][a-z0-9.+_-]{0,95}$/

// Only copy bounded hardware preferences from a previous task or terminal link.
// Assignment, image digest and host are output fields, never request fields.
export function preferences(d: HardwareRequest): HardwareRequest {
  const { node_count, gpu_count, gpu_type_id, gpu_tier, min_gpu_memory_gib, environment, launcher } = d
  if ((node_count !== undefined && node_count !== 1 && node_count !== 2) ||
      (node_count === 2 && (!gpu_count || gpu_count % 2 || launcher !== 'torchrun')) ||
      (gpu_count !== undefined && (!Number.isInteger(gpu_count) || gpu_count < 1 || gpu_count > 8)) ||
      (gpu_tier !== undefined && gpu_tier !== 'standard' && gpu_tier !== 'premium') ||
      [gpu_type_id, environment].some(v => v !== undefined && (typeof v !== 'string' || !id.test(v))) ||
      (min_gpu_memory_gib !== undefined && (!Number.isInteger(min_gpu_memory_gib) || min_gpu_memory_gib < 0 || min_gpu_memory_gib > 1024)) ||
      (launcher !== undefined && launcher !== 'python' && !(launcher === 'torchrun' && (gpu_count ?? 1) > 1))) {
    throw Error('请检查显卡、张数和启动方式。')
  }
  return { ...(node_count === 2 ? { node_count } : {}), gpu_count, gpu_type_id, gpu_tier, min_gpu_memory_gib, environment, launcher }
}

export function environmentLabel(profile: TrainingOption) {
  return 'PyTorch ' + profile.pytorch.split('+')[0] + ' · CUDA ' + profile.cuda
}

// Profiles describe the single-host limit. Pair sizes are independent,
// discrete certifications. A four-card pair never implies a three-card job.
export function pairCounts(profiles: TrainingOption[]) {
  return [...new Set(profiles.flatMap(p => Array.isArray(p.pairs) ? p.pairs
    .filter(pair => Number.isSafeInteger(pair?.cards) && pair.cards >= 2 && pair.cards <= 8 &&
      pair.cards % 2 === 0 && pair.cards <= 2 * p.max_cards && Array.isArray(pair.slots))
    .map(pair => pair.cards) : []))].sort((a, b) => a - b)
}

export function supportsCount(p: TrainingOption, cards: number, pair: boolean) {
  return pair ? pairCounts([p]).includes(cards) : cards <= p.max_cards
}

// For a new custom project the four-process checkpoint test needed
// more than 2 GiB per host. Use 2 GiB per rank when the account allows,
// and preserve any valid, manually sized request, including 4 GiB total.
export function pairBudget(draft: Partial<Resources>, cards: number, limitBytes?: number | null) {
  const split = (value: number | undefined, minimum: number, maximum: number) =>
    Math.min(maximum, Math.max(minimum, 2 * Math.ceil((value || 0) / 2)))
  const GiB = 2 ** 30
  const limitGiB = Math.floor((limitBytes ?? 0) / (2 * GiB)) * 2
  const suggested = Math.min(2 * cards, limitGiB)
  const memory = (draft.memory_gib ?? 0) < 4 ? suggested : draft.memory_gib
  return { cpu: split(draft.cpu, 2, 8), memory_gib: split(memory, 4, 32) }
}

export function matchesGPU(p: TrainingOption, d: HardwareRequest) {
  return p.gpu_tier === (d.gpu_tier ?? 'standard') && (!d.environment || p.environment === d.environment) &&
    (!d.gpu_type_id || d.gpu_type_id === p.gpu_type_id) && supportsCount(p, d.gpu_count ?? 1, d.node_count === 2) &&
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
export function hardwareSelection(options: Choices, draft: HardwareRequest & Partial<Resources>) {
  const { profiles, launchers } = options
  const catalog = Array.isArray(profiles) ? profiles.filter(validProfile) : []
  const tier = draft.gpu_tier ?? 'standard'
  const byTier = catalog.filter(p => p.gpu_tier === tier)
  const environment = draft.environment ?? byTier[0]?.environment
  const models = byTier.filter(p => p.environment === environment)
  const selected = models.find(p => p.gpu_type_id === draft.gpu_type_id)
  const choices = draft.gpu_type_id ? selected ? [selected] : [] : models
  const pairs = pairCounts(choices)
  const distributed = draft.node_count === 2
  const compatible = choices.filter(p => matchesGPU(p, draft))
  const count = draft.gpu_count ?? 1
  const maxCards = Math.max(1, ...choices.map(p => p.max_cards))
  const maxMemory = Math.max(0, ...choices.map(p => Math.floor(p.visible_memory_mib / 1024)))
  const sample = compatible.find(p => distributed ? p.pairs?.some(g => g.cards === count && g.slots.length > 0) :
    (p.max_free_on_node ?? 0) >= count) ?? compatible[0] ?? choices[0]
  const legacy = profiles === undefined
  const wantsHardware = Object.values(preferences(draft)).some(v => v !== undefined)
  const ddp = launchers?.includes('torchrun') === true
  let issue = ''
  if (legacy && wantsHardware) issue = '选卡功能暂不可用，请稍后重试。'
  if (!legacy && !compatible.length) issue = distributed ? '当前没有匹配的双机组合，请重新选卡。' :
    '没有匹配的单机配置，请调整显卡型号、张数或显存。'
  if (draft.launcher === 'torchrun' && !ddp) issue = '当前环境暂不支持 torchrun。'
  const unavailable = issue
  if (!issue && count > 1 && !draft.launcher) issue = '请选择多卡启动方式。'
  const request: HardwareRequest = legacy ? {} : {
    ...(distributed ? { node_count: 2 } : {}), gpu_count: count, gpu_tier: tier, environment, launcher: draft.launcher ?? 'python',
    ...(draft.gpu_type_id ? { gpu_type_id: draft.gpu_type_id } : {}),
    ...(draft.min_gpu_memory_gib ? { min_gpu_memory_gib: draft.min_gpu_memory_gib } : {}),
  }
  const capacity = distributed ? groupAvailability(compatible, count, draft) : trainingAvailability(compatible, count, draft)
  return { pairs: ddp ? pairs : [], distributed, capacity, catalog, models, compatible, sample, selected, maxCards, maxMemory, count, ddp, legacy, unavailable, issue, request }
}

function groupAvailability(options: TrainingOption[], count: number, draft: Partial<Resources>) {
  const slots = options.flatMap(p => p.pairs?.filter(pair => pair.cards === count).flatMap(pair => pair.slots) ?? [])
  const ready = slots.some(s => s?.cards === count && Number.isInteger(s.cpu) && Number.isInteger(s.memory_gib) &&
    s.cpu >= (draft.cpu ?? 2) && s.memory_gib >= (draft.memory_gib ?? 4))
  return { ready, text: ready ? '两台均可用' : !options.length ? '组合暂不可用' :
    slots.length ? '等待两台机器的 CPU 和内存' : '等待两台各空出 ' + count / 2 + ' 张' }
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

// Compute a preview only. Admission and the locked scheduling decision remain
// authoritative. In particular, never combine spare CPU and RAM across hosts.
export function trainingAvailability(options: TrainingOption[], count: number, { cpu, memory_gib }: Partial<Resources>) {
  const text = availability(options, count)
  const candidates = options.filter(p => (p.max_free_on_node ?? 0) >= count)
  if (!candidates.length) return { ready: false, text }
  if (!cpu || !memory_gib || candidates.every(p => p.slots === undefined)) return { ready: true, text }

  const slots = candidates.flatMap(p => Array.isArray(p.slots) ? p.slots : []).filter(slot => slot &&
    Number.isInteger(slot.cards) && slot.cards >= count &&
    Number.isInteger(slot.cpu) && slot.cpu >= 0 && slot.cpu <= 8 &&
    Number.isInteger(slot.memory_gib) && slot.memory_gib >= 0 && slot.memory_gib <= 32)
  if (slots.some(slot => slot.cpu >= cpu && slot.memory_gib >= memory_gib)) {
    return { ready: true, text: count === 1 ? '有可用节点' : '同机可用 ' + count + ' 张' }
  }
  if (!slots.length || options.some(p => p.max_free_on_node === null) ||
    candidates.some(p => !Array.isArray(p.slots))) return { ready: false, text: '空闲情况待更新' }

  const enoughCPU = slots.some(slot => slot.cpu >= cpu)
  const enoughMemory = slots.some(slot => slot.memory_gib >= memory_gib)
  const resource = enoughCPU === enoughMemory ? 'CPU 和内存' : enoughCPU ? '内存' : 'CPU'
  return { ready: false, text: '有空卡，需等同机' + (resource.startsWith('CPU') ? ' ' : '') + resource }
}

// torchrun only describes process launch. Only the built-in example has a
// known parallelism strategy. A student's script can use FSDP or another one.
export function launchMethod(spec: TrainingSpec) {
  if (spec.launcher !== 'torchrun') return 'Python'
  return spec.project_source === 'example' ? 'torchrun · DDP' : 'torchrun'
}

export function jobGPU(job: TrainingJob) {
  const { spec, placement } = job
  const model = placement?.product ?? (spec.gpu_type_id === 'tesla-t4-16gb' || !spec.gpu_count ? 'Tesla T4' :
    spec.gpu_type_id ?? '自动选择')
  return model + ' × ' + (spec.gpu_count ?? 1) + (spec.node_count === 2 ? ' · 双机' : '')
}
