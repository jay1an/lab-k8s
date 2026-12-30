import type { CreditEntry, CreditSummary } from '../api/credits'

const pointFormat = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })
export function points(seconds: number) {
  if (seconds !== 0 && Math.abs(seconds) < 36) return seconds < 0 ? '−<0.01' : '<0.01'
  return pointFormat.format(seconds / 3600)
}

export function balance(v: CreditSummary) {
  const available = v.available_point_seconds
  const prefix = available < 0 ? (v.held_point_seconds > 0 ? '含预留超出 ' : '超出 ') : '可用 '
  return prefix + points(Math.abs(available)) + ' 分'
}

// Use every compatible model, never today's first available device as a
// prediction of the GPU that will actually be free at dispatch.
export function estimate(rates: Record<string, number>, models: string[], count: number, minutes?: number) {
  if (
    !models.length ||
    !Number.isInteger(count) ||
    count < 1 ||
    (minutes !== undefined && (!Number.isInteger(minutes) || minutes < 1 || minutes > 1440))
  )
    return ''
  const values = models.map((id) => (Object.hasOwn(rates, id) ? rates[id] : 0))
  if (values.some((v) => !v)) return '部分显卡费率待确认'
  const scale = count * (minutes === undefined ? 3600 : minutes * 60)
  const min = Math.min(...values) * scale
  const max = Math.max(...values) * scale
  const range = min === max ? points(max) : points(min) + ' 至 ' + points(max)
  return minutes === undefined ? '每小时 ' + range + ' 分' : '运行至时限约 ' + range + ' 分'
}

export function shiftMonth(period: string, delta: 1 | -1) {
  const [year, month] = period.split('-').map(Number)
  const next = year * 12 + month - 1 + delta
  return Math.floor(next / 12) + '-' + String((next % 12) + 1).padStart(2, '0')
}

const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})
export const assignedAt = (entry: CreditEntry) => dateFormat.format(new Date(entry.assigned_at))

export function entryStatus(v: CreditEntry) {
  if (v.outcome)
    return {
      completed: '已完成',
      script_error: '脚本报错',
      deadline: '已达时限',
      cancelled: '已取消',
      stopped: '已停止',
      platform_failure: '平台故障 · 免计',
      not_started: '未启动 · 免计',
      unconfirmed: '结束记录不完整 · 免计',
    }[v.outcome]
  return { starting: '启动中', running: '运行中', closed: '已结束', waived: '免计' }[v.state]
}
