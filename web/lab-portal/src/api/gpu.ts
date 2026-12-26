import type { components } from './storage-schema'
import type { AccessRequest, Grant, Me } from './types'
import type { GPUType } from './environments'
import { formatBytes } from '../lib/format'

export function requestGPUType(request: AccessRequest): string | null {
  return request.spec.gpu_type_id ?? null
}
export function grantGPUType(grant: Grant): string | null {
  return grant.spec.max_spec.gpu_type_id ?? null
}

/** 只使用目录真实字段；可见显存优先，绝不把标称 16GiB 当可见 15GiB。 */
export function gpuTypeDisplay(
  typeId: string | null | undefined,
  count: number,
  type?: GPUType | null,
): string {
  if (!typeId) return '型号未记录/无法确认'
  if (!type) return `${typeId} × ${count} 张整卡（目录无此型号，显存无法确认）`
  const parts = [`${type.product_name}（${typeId}）`, `${count} 张整卡`]
  if (type.visible_memory_bytes && type.visible_memory_bytes > 0)
    parts.push(`可见显存 ${formatBytes(type.visible_memory_bytes)}`)
  else if (type.nominal_memory_bytes && type.nominal_memory_bytes > 0)
    parts.push(`标称显存 ${formatBytes(type.nominal_memory_bytes)}`)
  else if (type.memory_bytes > 0) parts.push(`显存 ${formatBytes(type.memory_bytes)}`)
  else parts.push('显存未提供')
  if (type.mixed_card_node) parts.push('混卡节点，无法确认精确分配')
  return parts.join(' · ')
}

export function gpuRequestLabel(typeId: string | null, count: number, type?: GPUType | null): string {
  return gpuTypeDisplay(typeId, count, type)
}

export function activeGrantCount(me: Me | null, pool: string): number {
  if (!me) return 0
  const now = Date.now()
  const grant = me.grants.find(
    (item) =>
      item.spec.gpu_scope !== 'training' &&
      item.spec.pool === pool &&
      item.state === 'ACTIVE' &&
      new Date(item.valid_from).getTime() <= now &&
      new Date(item.valid_until).getTime() > now,
  )
  if (!grant) return 0
  return Math.max(1, (grant.spec.max_spec.gpu_standard ?? 0) + (grant.spec.max_spec.gpu_premium ?? 0))
}

type Schema = components['schemas']
export type GPUAuthorizationItem = Schema['GPUAuthorizationItem']
export type GPUPoolAuthorization = Schema['GPUPoolAuthorization']
export type GPUAuthorizationView = Schema['GPUAuthorizationView']
