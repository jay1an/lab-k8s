import { uuid } from './uuid'
import type { components } from './credits-schema'
import type { PortalTransport } from './transport'

type Schema = components['schemas']
export type CreditStatement = Schema['Statement']
export type CreditEntry = Schema['Entry']
export type CreditAddition = Schema['Addition']
export type CreditSummary = Schema['CreditSummary']
export type CreditMember = Schema['CreditMember']
export type CreditOverview = Schema['CreditOverview']
export type GPUActivity = Schema['GPUActivity']
export type LiveNode = Schema['LiveNode']
export type LiveDevice = Schema['LiveDevice']
export type GPUWait = Schema['GPUWait']
export type GPUUser = Schema['GPUUser']

const count = (n: number) => Number.isSafeInteger(n) && n >= 0
const time = (v: string) => typeof v === 'string' && Number.isFinite(Date.parse(v))
const optionalTime = (v: string | null) => v === null || time(v)
const monthKey = /^\d{4}-(0[1-9]|1[012])$/

function validTotals(v: Schema['Totals']) {
  return [
    v.card_seconds,
    v.used_point_seconds,
    v.held_point_seconds,
    v.returned_point_seconds,
    v.waived_point_seconds,
  ].every(count)
}

function validSummary(v: CreditSummary) {
  return (
    validTotals(v) &&
    [v.monthly_credits, v.extra_credits, v.entry_count, v.review_count].every(count) &&
    v.review_count <= v.entry_count &&
    Number.isSafeInteger(v.available_point_seconds) &&
    v.available_point_seconds ===
      (v.monthly_credits + v.extra_credits) * 3600 - v.used_point_seconds - v.held_point_seconds
  )
}

function matchingPeriod(v: CreditOverview | CreditStatement, month?: string) {
  return (
    v?.simulated === true &&
    monthKey.test(v.period) &&
    monthKey.test(v.current_period) &&
    v.period === (month || v.current_period) &&
    v.period <= v.current_period
  )
}

function validate(v: CreditStatement, month?: string) {
  if (
    !matchingPeriod(v, month) ||
    !validSummary(v) ||
    !v.points_per_hour ||
    !Object.values(v.points_per_hour).every((n) => Number.isSafeInteger(n) && n > 0) ||
    !Array.isArray(v.items) ||
    v.items.length > 25 ||
    v.items.length > v.entry_count ||
    (v.next_cursor != null && (typeof v.next_cursor !== 'string' || v.next_cursor.length > 160)) ||
    v.items.some(
      (item) =>
        !item ||
        !validTotals(item) ||
        !uuid(item.id) ||
        typeof item.gpu_type_id !== 'string' ||
        typeof item.review !== 'boolean' ||
        ![item.points_per_hour, item.queue_seconds, item.max_seconds].every(
          (n) => Number.isSafeInteger(n) && n >= 0,
        ) ||
        !Number.isSafeInteger(item.cards) ||
        item.cards < 1 ||
        !['training', 'workspace'].includes(item.source) ||
        !['starting', 'running', 'closed', 'waived'].includes(item.state) ||
        !Number.isFinite(Date.parse(item.assigned_at)),
    )
  )
    throw new Error('暂时无法核对模拟用量。')
  return v
}

function validUser(v: GPUUser) {
  return typeof v?.username === 'string' && !!v.username.trim() && typeof v.display_name === 'string'
}

function validMember(v: CreditMember) {
  return (
    validUser(v) &&
    uuid(v.coder_user_id) &&
    validSummary(v) &&
    ['active', 'suspended'].includes(v.status) &&
    (v.academic_role === undefined || ['student', 'teacher', 'both'].includes(v.academic_role)) &&
    typeof v.is_admin === 'boolean' &&
    typeof v.verification === 'boolean' &&
    count(v.training_card_seconds) &&
    v.training_card_seconds <= v.card_seconds &&
    count(v.training_count) &&
    v.training_count <= v.entry_count &&
    count(v.open_count) &&
    v.open_count <= v.entry_count
  )
}

function validDevice(d: LiveDevice) {
  return (
    d &&
    count(d.index) &&
    (d.model === null || typeof d.model === 'string') &&
    (d.utilization_percent === null ||
      (Number.isFinite(d.utilization_percent) &&
        d.utilization_percent >= 0 &&
        d.utilization_percent <= 100)) &&
    (d.memory_used_bytes === null || count(d.memory_used_bytes)) &&
    (d.memory_total_bytes === null || count(d.memory_total_bytes)) &&
    ['allocated', 'unallocated', 'unknown'].includes(d.allocation) &&
    (d.occupant === undefined ||
      (d.allocation === 'allocated' &&
        validUser(d.occupant) &&
        ['training', 'workspace'].includes(d.occupant.source)))
  )
}

function validNode(n: LiveNode) {
  return (
    n &&
    typeof n.name === 'string' &&
    !!n.name &&
    ['ready', 'paused', 'unready', 'unknown'].includes(n.state) &&
    count(n.allocatable) &&
    (n.allocated === null || count(n.allocated)) &&
    [n.sample_at, n.sample_until, n.allocations_until, n.assignment_until].every(optionalTime) &&
    typeof n.complete === 'boolean' &&
    Array.isArray(n.devices) &&
    n.devices.every(validDevice) &&
    new Set(n.devices.map((d) => d.index)).size === n.devices.length
  )
}

export class GPUCredits {
  constructor(private readonly http: PortalTransport) {}
  async overview(period?: string) {
    const v = await this.http.request<CreditOverview>('GET', '/admin/gpu-credits', { query: { period } })
    if (
      !matchingPeriod(v, period) ||
      !time(v.as_of) ||
      !time(v.tracking_since) ||
      !Array.isArray(v.items) ||
      !v.items.every(validMember) ||
      new Set(v.items.map((r) => r.coder_user_id)).size !== v.items.length ||
      !Array.isArray(v.pending_students) ||
      !v.pending_students.every(validUser)
    )
      throw new Error('暂时无法核对月度积分。')
    return v
  }

  async activity() {
    const v = await this.http.request<GPUActivity>('GET', '/admin/gpu-activity')
    if (
      !time(v?.as_of) ||
      !Array.isArray(v.queue) ||
      v.queue.some(
        (row) =>
          !validUser(row) ||
          !count(row.cards) ||
          !row.cards ||
          !optionalTime(row.queued_at) ||
          typeof row.reason !== 'string',
      ) ||
      (v.cluster !== null &&
        (!time(v.cluster?.fresh_until) ||
          !Array.isArray(v.cluster.nodes) ||
          !v.cluster.nodes.every(validNode) ||
          new Set(v.cluster.nodes.map((n) => n.name)).size !== v.cluster.nodes.length))
    )
      throw new Error('暂时无法核对集群用量。')
    return v
  }

  async read(owner?: string, period?: string, cursor?: string) {
    const target = owner ? '/admin/users/' + encodeURIComponent(owner) : '/me'
    const result = await this.http.request<CreditStatement>('GET', target + '/gpu-credits', {
      query: { period, cursor },
    })
    return validate(result, period)
  }

  async add(owner: string, body: CreditAddition) {
    const result = await this.http.request<{ recorded: true }>(
      'POST',
      '/admin/users/' + encodeURIComponent(owner) + '/gpu-credits/additions',
      {
        body,
        idempotencyKey: body.request_id,
      },
    )
    if (result?.recorded !== true) throw new Error('请核对追加结果。')
  }
}
