import type { components } from './credits-schema'
import type { PortalTransport } from './transport'
import { count, optionalTime, time, validUser } from './gpuValidation'

type Schema = components['schemas']
export type GPUHistory = Schema['GPUHistory']
export type HistoryBucket = Schema['GPUHistoryBucket']
export type GPUHistoryUser = Schema['GPUHistoryUser']
export type HistorySpan = Schema['GPUHistorySpan']
export type HistoryGrain = GPUHistory['grain']
export type HistoryQuery = { grain: HistoryGrain; date?: string; focus?: string }

// Policy keeps whole lab days. A week or month can begin before the
// oldest retained midnight even when its final day is selectable.
export const firstMidnight = (v: GPUHistory) => Date.parse(v.first_date + 'T00:00:00+08:00')

const sizes: Record<HistoryGrain, number> = { hour: 24, day: 14, week: 12, month: 12 }
const date = (s: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(s) && time(s) && new Date(s).toISOString().slice(0, 10) === s
const percent = (v: number | null) => v !== null && Number.isFinite(v) && v >= 0 && v <= 100

function measured(v: HistoryBucket | GPUHistoryUser) {
  return (
    count(v.measured_ms) &&
    (v.measured_ms === 0 ? v.utilization_percent === null : percent(v.utilization_percent))
  )
}

function validBucket(b: HistoryBucket) {
  return (
    b &&
    time(b.start) &&
    time(b.end) &&
    Date.parse(b.end) > Date.parse(b.start) &&
    measured(b) &&
    count(b.capacity_ms) &&
    count(b.allocation_known_ms) &&
    count(b.assigned_ms) &&
    b.measured_ms <= b.capacity_ms &&
    b.allocation_known_ms <= b.capacity_ms &&
    b.assigned_ms <= b.allocation_known_ms
  )
}

function validSpan(e: HistorySpan, v: GPUHistory) {
  if (!e || !time(e.start) || !time(e.observed_until)) return false
  const start = Date.parse(e.start),
    end = Date.parse(e.observed_until)
  const overlap =
    Math.min(end, Date.parse(v.selection.end)) -
    Math.max(start, Date.parse(v.selection.start), firstMidnight(v))
  return (
    end - start >= v.quiet_minutes * 60000 &&
    e.overlap_ms > 0 &&
    e.overlap_ms === overlap &&
    typeof e.node === 'string' &&
    !!e.node &&
    typeof e.current === 'boolean' &&
    Array.isArray(e.devices) &&
    e.devices.length > 0 &&
    e.devices.length <= 64 &&
    new Set(e.devices).size === e.devices.length &&
    e.devices.every((i) => count(i) && i < 64) &&
    count(e.peak_memory_bytes) &&
    e.peak_memory_bytes < v.low_bytes &&
    percent(e.peak_utilization_percent) &&
    e.peak_utilization_percent < v.low_percent
  )
}

function validUsage(u: GPUHistoryUser, v: GPUHistory) {
  return (
    validUser(u) &&
    typeof u.verification === 'boolean' &&
    ['training', 'workspace'].includes(u.source) &&
    measured(u) &&
    [u.assigned_ms, u.quiet_count, u.current_count, u.low_compute_ms, u.quiet_card_ms].every(count) &&
    u.assigned_ms > 0 &&
    u.assigned_ms >= u.measured_ms &&
    u.measured_ms >= u.low_compute_ms &&
    u.low_compute_ms >= u.quiet_card_ms &&
    u.quiet_count >= u.current_count &&
    (u.peak_memory_bytes === null || count(u.peak_memory_bytes)) &&
    (u.quiet_count === 0
      ? u.longest === null && u.quiet_card_ms === 0
      : !!u.longest && validSpan(u.longest, v)) &&
    Array.isArray(u.recent) &&
    u.recent.length === Math.min(5, u.quiet_count) &&
    u.recent.every((e) => validSpan(e, v) && e.overlap_ms <= (u.longest?.overlap_ms ?? 0))
  )
}

function validRange(v: GPUHistory, q: HistoryQuery) {
  if (
    !v ||
    v.grain !== q.grain ||
    !date(v.today) ||
    !date(v.date) ||
    !date(v.first_date) ||
    v.first_date > v.today ||
    v.date !== (q.date ?? v.today) ||
    v.date > v.today ||
    !(v.previous_date === '' || (date(v.previous_date) && v.previous_date < v.date)) ||
    !(v.next_date === '' || (date(v.next_date) && v.next_date > v.date && v.next_date <= v.today)) ||
    !Array.isArray(v.buckets) ||
    v.buckets.length !== sizes[v.grain] ||
    !v.buckets.every((b, i) => validBucket(b) && (!i || v.buckets[i - 1].end === b.start)) ||
    !validBucket(v.selection)
  )
    return false
  const rows = q.focus ? v.buckets.filter((b) => b.start === q.focus) : v.buckets
  return (
    rows.length > 0 &&
    v.selection.start === rows[0].start &&
    v.selection.end === rows[rows.length - 1].end &&
    (['capacity_ms', 'measured_ms', 'allocation_known_ms', 'assigned_ms'] as const).every(
      (key) => rows.reduce((sum, row) => sum + row[key], 0) === v.selection[key],
    )
  )
}

export async function readGPUHistory(http: PortalTransport, query: HistoryQuery) {
  const v = await http.request<GPUHistory>('GET', '/admin/gpu-history', { query })
  if (
    !validRange(v, query) ||
    !time(v.as_of) ||
    !optionalTime(v.tracking_since) ||
    !optionalTime(v.last_sample_at) ||
    !count(v.cards) ||
    !count(v.fresh_cards) ||
    v.fresh_cards > v.cards ||
    !count(v.quiet_minutes) ||
    !v.quiet_minutes ||
    !percent(v.low_percent) ||
    !count(v.low_bytes) ||
    !Array.isArray(v.users) ||
    !v.users.every((u) => validUsage(u, v)) ||
    v.users.reduce((sum, u) => sum + u.assigned_ms, 0) > v.selection.assigned_ms
  )
    throw new Error('暂时无法核对 GPU 历史用量。')
  return v
}
