import { GiB, millicoresPerCpu, quotaGiB } from './resourceUnits'
import type { PoolId, ResourceSpec } from '../api/types'
import { copy, grantStateZh, homeStatusZh, LAB_TIME_ZONE, poolLabelZh, requestStatusZh, tierLabelZh } from '../i18n/zh'

export const UNKNOWN = copy.common.unknown
export const NOT_CONFIGURED = copy.common.notConfigured

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return UNKNOWN
  if (bytes === 0) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KiB`
  if (bytes < GiB) return `${(bytes / 1024 ** 2).toFixed(1)} MiB`
  return `${(bytes / GiB).toFixed(bytes % GiB === 0 ? 0 : 1)} GiB`
}

/** 上限为 null 表示“未配置”，不能显示成 0。 */
export function formatLimit(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return NOT_CONFIGURED
  return formatResourceBytes(bytes)
}

// Limits and requested resources are compared byte-for-byte. Avoid the
// one-decimal rounding used for sampled throughput and disk usage.
export function formatResourceBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isSafeInteger(bytes)) return UNKNOWN
  if (bytes === 0) return '0 B'
  const amount = quotaGiB(bytes)
  if (Number(amount.toFixed(3)) === amount) return `${amount} GiB`
  if (bytes % 2 ** 20 === 0) return `${bytes / 2 ** 20} MiB`
  // An available balance can be a difference of two rounded requests.
  // Only show a coarse estimate as such, never as an exact limit.
  return bytes < 1024 ? formatBytes(bytes) : '约 ' + formatBytes(bytes)
}

export function formatCpu(millicores: number | null | undefined): string {
  if (millicores === null || millicores === undefined) return UNKNOWN
  return `${millicores / millicoresPerCpu} vCPU`
}

export function formatCpuLimit(millicores: number | null | undefined): string {
  if (millicores === null || millicores === undefined) return NOT_CONFIGURED
  return formatCpu(millicores)
}

export function formatSpec(spec: ResourceSpec | undefined): string {
  if (!spec) return '—'
  const parts = [formatCpu(spec.cpu_millicores), formatResourceBytes(spec.memory_bytes) + ' 内存']
  if (spec.gpu_standard > 0) parts.push(`${spec.gpu_standard} 张标准 GPU`)
  if (spec.gpu_premium > 0) parts.push(`${spec.gpu_premium} 张高性能 GPU`)
  if (spec.scratch_bytes && spec.scratch_bytes > 0) {
    parts.push(formatResourceBytes(spec.scratch_bytes) + ' Scratch')
  }
  return parts.join(' · ')
}

/**
 * 时间统一按实验室时区（新加坡）显示，避免预览机器使用 UTC 造成误读。
 * 页面在数据来源处标注“新加坡时间”。
 */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return UNKNOWN
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return UNKNOWN
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: LAB_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

/** Same-day grants only need one date. Keep the time with its date on small screens. */
export function formatGrantPeriod(from: string, until: string): string {
  const start = formatDateTime(from)
  const end = formatDateTime(until)
  const date = start.match(/^\d{4}\/\d\d\/\d\d\s/)?.[0]
  const finish = date && end.startsWith(date) ? end.slice(date.length) : end
  return start.replace(/\s/g, '\u00a0') + ' 至 ' + finish.replace(/\s/g, '\u00a0')
}

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return UNKNOWN
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return UNKNOWN
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: LAB_TIME_ZONE,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(date)
}

export function formatRelative(iso: string | null | undefined): string {
  if (!iso) return UNKNOWN
  const date = new Date(iso).getTime()
  if (Number.isNaN(date)) return UNKNOWN
  const deltaSeconds = Math.round((date - Date.now()) / 1000)
  const abs = Math.abs(deltaSeconds)
  if (abs < 60) return deltaSeconds >= 0 ? '马上' : '刚刚'
  const units: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ['day', 86400],
    ['hour', 3600],
    ['minute', 60],
  ]
  for (const [unit, size] of units) {
    if (abs >= size) {
      const value = Math.round(deltaSeconds / size)
      return new Intl.RelativeTimeFormat('zh-CN', { numeric: 'auto' }).format(value, unit)
    }
  }
  return formatDateTime(iso)
}

export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds)) return UNKNOWN
  if (seconds < 60) return `${seconds} 秒`
  const minutes = seconds / 60
  if (minutes < 60) return `${minutes % 1 === 0 ? minutes : minutes.toFixed(1)} 分钟`
  const hours = seconds / 3600
  if (hours < 48 && Number.isInteger(minutes) && minutes % 60 !== 0) {
    return `${Math.floor(hours)} 小时 ${minutes % 60} 分钟`
  }
  if (hours < 48) return `${hours % 1 === 0 ? hours : hours.toFixed(1)} 小时`
  const days = seconds / 86400
  return `${days % 1 === 0 ? days : days.toFixed(1)} 天`
}

export function shortId(id: string | null | undefined): string {
  if (!id) return UNKNOWN
  return id.length > 18 ? `${id.slice(0, 8)}…${id.slice(-4)}` : id
}

export function tierLabel(tier: string): string {
  return tierLabelZh(tier)
}

export function poolLabel(pool: PoolId | string | undefined): string {
  return poolLabelZh(pool)
}

export function requestStatusLabel(status: string): string {
  return requestStatusZh(status)
}

export function grantStateLabel(state: string): string {
  return grantStateZh(state)
}

export function homeStatusLabel(status: string): string {
  return homeStatusZh(status)
}
