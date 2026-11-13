import type { PoolId, Tier } from '../api/types'

export const UNKNOWN = 'Unavailable'
export const NOT_CONFIGURED = 'Not configured'

const GIB = 1024 ** 3

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return UNKNOWN
  if (bytes === 0) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KiB`
  if (bytes < GIB) return `${(bytes / 1024 ** 2).toFixed(1)} MiB`
  return `${(bytes / GIB).toFixed(bytes % GIB === 0 ? 0 : 1)} GiB`
}

/** Limits use `null` for "not configured" and must never look like zero. */
export function formatLimit(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return NOT_CONFIGURED
  return formatBytes(bytes)
}

export function formatCpu(millicores: number | null | undefined): string {
  if (millicores === null || millicores === undefined) return UNKNOWN
  const cores = millicores / 1000
  return `${cores.toFixed(Number.isInteger(cores) ? 0 : 1)} vCPU`
}

export function formatCpuLimit(millicores: number | null | undefined): string {
  if (millicores === null || millicores === undefined) return NOT_CONFIGURED
  return formatCpu(millicores)
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined) return UNKNOWN
  return String(value)
}

export function formatCountLimit(value: number | null | undefined): string {
  if (value === null || value === undefined) return NOT_CONFIGURED
  return String(value)
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return UNKNOWN
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return UNKNOWN
  // Dates follow the viewer's time zone but stay in English, matching the
  // rest of the product copy.
  return new Intl.DateTimeFormat('en-US', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

export function formatRelative(iso: string | null | undefined): string {
  if (!iso) return UNKNOWN
  const date = new Date(iso).getTime()
  if (Number.isNaN(date)) return UNKNOWN
  const deltaSeconds = Math.round((date - Date.now()) / 1000)
  const abs = Math.abs(deltaSeconds)
  if (abs < 60) return deltaSeconds >= 0 ? 'in a moment' : 'just now'
  const units: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ['day', 86400],
    ['hour', 3600],
    ['minute', 60],
  ]
  for (const [unit, size] of units) {
    if (abs >= size) {
      const value = Math.round(deltaSeconds / size)
      return new Intl.RelativeTimeFormat('en', { numeric: 'auto' }).format(value, unit)
    }
  }
  return formatDateTime(iso)
}

export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds)) return UNKNOWN
  if (seconds < 60) return `${seconds}s`
  const minutes = seconds / 60
  if (minutes < 60) return `${minutes % 1 === 0 ? minutes : minutes.toFixed(1)} min`
  const hours = seconds / 3600
  if (hours < 48) return `${hours % 1 === 0 ? hours : hours.toFixed(1)} h`
  const days = seconds / 86400
  return `${days % 1 === 0 ? days : days.toFixed(1)} d`
}

export function shortId(id: string | null | undefined): string {
  if (!id) return UNKNOWN
  return id.length > 18 ? `${id.slice(0, 8)}…${id.slice(-4)}` : id
}

export function tierLabel(tier: Tier | string): string {
  switch (tier) {
    case 'basic':
      return 'Basic Member'
    case 'gpu':
      return 'GPU Member'
    case 'advanced':
      return 'All-Pool Member'
    default:
      return tier
  }
}

export function poolLabel(pool: PoolId | string | undefined): string {
  switch (pool) {
    case 'cpu':
      return 'CPU Pool'
    case 'gpu-standard':
      return 'Standard GPU Pool'
    case 'gpu-premium':
      return 'Premium GPU Pool'
    case 'system':
      return 'System Pool'
    default:
      return pool ?? UNKNOWN
  }
}

export function requestStatusLabel(status: string): string {
  switch (status) {
    case 'PENDING':
      return 'Pending approval'
    case 'APPROVED':
      return 'Approved'
    case 'REJECTED':
      return 'Rejected'
    case 'CANCELLED':
      return 'Withdrawn'
    case 'EXPIRED':
      return 'Expired'
    default:
      return status
  }
}

export function grantStateLabel(state: string): string {
  switch (state) {
    case 'SCHEDULED':
      return 'Scheduled'
    case 'ACTIVE':
      return 'Active'
    case 'EXPIRED':
      return 'Expired'
    case 'REVOKED':
      return 'Revoked'
    case 'EXHAUSTED':
      return 'Exhausted'
    default:
      return state
  }
}

export function homeStatusLabel(status: string): string {
  switch (status) {
    case 'NOT_CONFIGURED':
      return 'Not configured'
    case 'PROVISIONING':
      return 'Provisioning'
    case 'READY':
      return 'Ready'
    case 'FAILED':
      return 'Failed'
    case 'SUSPENDED':
      return 'Suspended'
    default:
      return status
  }
}
