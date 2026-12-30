import type { GPUHistory, HistoryBucket, HistoryGrain, GPUHistoryUser, HistorySpan } from '../api/gpuHistory'
import { firstMidnight } from '../api/gpuHistory'
import { LAB_TIME_ZONE } from '../i18n/zh'
import { cardTime } from './adminGPU'

export const grains: Record<HistoryGrain, string> = {
  hour: '按小时',
  day: '按天',
  week: '按周',
  month: '按月',
}
const number = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
const labDate = new Intl.DateTimeFormat('sv-SE', {
  timeZone: LAB_TIME_ZONE,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})
const labHour = new Intl.DateTimeFormat('en-GB', {
  timeZone: LAB_TIME_ZONE,
  hour: '2-digit',
  hourCycle: 'h23',
})
const day = (iso: string | number) => labDate.format(new Date(iso))

export function pct(value: number | null) {
  if (value === null) return '—'
  if (value > 0 && value < 0.05) return '<0.1%'
  if (value >= 99.95 && value < 100) return '>99.9%'
  return number.format(value) + '%'
}

export const ratio = (a: number, b: number) => (b ? (100 * a) / b : null)
export const allocation = (b: HistoryBucket) => ratio(b.assigned_ms, b.allocation_known_ms)
export const coverage = (b: HistoryBucket) => ratio(b.measured_ms, b.capacity_ms)
export const focused = (v: GPUHistory) =>
  v.selection.start !== v.buckets[0].start || v.selection.end !== v.buckets.at(-1)?.end

export function cardDuration(ms: number) {
  if (ms === 0) return '0 卡时'
  if (ms < 1000) return '<1 卡秒'
  if (ms >= 60000 && ms < 3600000) return number.format(ms / 60000) + ' 卡分钟'
  return cardTime(ms / 1000)
}

export function axisLabel(b: HistoryBucket, grain: HistoryGrain) {
  const parts = day(b.start).split('-')
  if (grain === 'hour') return labHour.format(new Date(b.start)) + '时'
  if (grain === 'month') return Number(parts[1]) + '月'
  return Number(parts[1]) + '/' + Number(parts[2])
}

export function rangeLabel(b: HistoryBucket, grain: HistoryGrain) {
  const from = day(b.start)
  const until = day(Date.parse(b.end) - 1)
  if (grain === 'hour' && Date.parse(b.end) - Date.parse(b.start) === 3600000) {
    const hour = Number(labHour.format(new Date(b.start)))
    return (
      from.slice(5).replace('-', '/') +
      ' ' +
      String(hour).padStart(2, '0') +
      ':00 – ' +
      String(hour + 1).padStart(2, '0') +
      ':00'
    )
  }
  const short = (v: string) => v.slice(5).replace('-', '/')
  if (grain === 'month') {
    if (from.slice(0, 7) === until.slice(0, 7)) return from.slice(0, 7).replace('-', '/')
    return from.slice(0, 7).replace('-', '/') + ' – ' + until.slice(0, 7).replace('-', '/')
  }
  if (from === until) return from.replaceAll('-', '/')
  if (from.slice(0, 4) === until.slice(0, 4))
    return from.slice(0, 4) + '/' + short(from) + ' – ' + short(until)
  return from.replaceAll('-', '/') + ' – ' + until.replaceAll('-', '/')
}

// Calendar boundaries are ISO strings with UTC+8 offsets from Policy.
// The browser can be in a different time zone.
export function usableBucket(v: GPUHistory, b: HistoryBucket) {
  return Date.parse(b.start) <= Date.parse(v.as_of) && (b.measured_ms > 0 || b.allocation_known_ms > 0)
}

export function bucketStatus(v: GPUHistory, b: HistoryBucket) {
  if (Date.parse(b.start) > Date.parse(v.as_of)) return '尚未到达'
  if (!v.tracking_since) return '等待首次采样'
  if (Date.parse(b.end) <= Date.parse(v.tracking_since)) return '记录开始前'
  if (Date.parse(b.end) <= firstMidnight(v)) return '已过保留期'
  if (!usableBucket(v, b)) return '暂无有效采样'
  return ''
}

export function quietEvidence(user: GPUHistoryUser): HistorySpan[] {
  const longest = user.longest
  if (
    !longest ||
    user.recent.some(
      (s) =>
        s.start === longest.start && s.node === longest.node && s.devices.join() === longest.devices.join(),
    )
  )
    return user.recent
  return [...user.recent, longest]
}
