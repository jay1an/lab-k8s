import { validSize, workspaceUnits } from './resourceUnits'
import type { CreateRequest, ResourceSpec } from '../api/types'
import { purposeLimit, textLimit } from './applications'
import type { WorkspacePool } from './workspace_catalog'

export interface ApplicationFields {
  duration: string
  gpu: string
  vcpu: string
  memory: string
  reason: string
}

interface Limits {
  pool: WorkspacePool
  task: boolean
  counts?: number[]
  maxCards: number
  maxHours: number
}

// The preview and the actual request must agree. Workspace grants add
// concurrent cards for hours. Training asks for the total for one run.
export function requestInput(fields: ApplicationFields, { pool, task, maxCards, maxHours, counts }: Limits) {
  const { gpu, duration, vcpu, memory } = fields
  const cpu = pool === 'cpu'
  const cards = Number(gpu)
  const time = Number(duration)
  const validCount = Number.isInteger(cards) && cards >= 1 && cards <= maxCards && (!task || !counts || counts.includes(cards))
  const maxDuration = task ? 1440 : maxHours
  const validTime =
    Number.isFinite(time) && time >= 1 && time <= maxDuration && (!task || Number.isInteger(time))
  const validResources = validSize(vcpu) && validSize(memory)
  const spec: ResourceSpec = {
    ...workspaceUnits(vcpu, memory),
    gpu_standard: 0,
    gpu_premium: 0,
  }
  const seconds = Math.round(time * (task ? 60 : 3600))
  const reason = fields.reason.trim()
  const purpose = textLimit(reason, purposeLimit)
  function check() {
    if (cpu && task) return '请选择训练资源池。'
    if (task && counts && !validCount) return '可选的显卡张数为 ' + counts.join('、') + '。'
    if (!cpu && !validCount) return '请输入 1 至 ' + maxCards + ' 之间的整卡数。'
    if (cpu && !(+vcpu >= 0.25 && +vcpu <= 64)) return 'CPU 需在 0.25 至 64 vCPU 之间。'
    if (cpu && !(+memory >= 0.5 && +memory <= 512)) return '内存需在 0.5 至 512 GiB 之间。'
    if (cpu && !validResources) return 'CPU 和内存请填正数，最多三位小数。'
    if (!validTime)
      return task ? '请填写 1 至 1440 之间的整数分钟。' : '时长需在 1 至 ' + maxHours + ' 小时之间。'
    if (!reason) return '请填写申请用途。'
    if (purpose.excess) return '用途过长，请保留 ' + purposeLimit + ' 个字符以内。'
    return null
  }

  const validation = check()
  const body: CreateRequest | null = validation
    ? null
    : {
        pool,
        duration_seconds: seconds,
        reason,
        ...(cpu
          ? { spec }
          : {
              gpu_tier: pool === 'gpu-premium' ? 'premium' : 'standard',
              gpu_scope: task ? 'training' : 'tier_extra',
              gpu_count: cards,
            }),
      }
  return {
    fields,
    cpu,
    task,
    counts,
    maxCards,
    maxHours,
    cards,
    spec,
    seconds,
    validCount,
    validResources,
    validTime,
    maxDuration,
    purpose,
    validation,
    body,
  }
}
