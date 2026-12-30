import { uuid } from './uuid'
import type { components } from './credits-schema'
import type { PortalTransport } from './transport'

type Schema = components['schemas']
export type CreditStatement = Schema['Statement']
export type CreditEntry = Schema['Entry']
export type CreditAddition = Schema['Addition']

function validTotals(v: Schema['Totals']) {
  return [
    v.card_seconds,
    v.used_point_seconds,
    v.held_point_seconds,
    v.returned_point_seconds,
    v.waived_point_seconds,
  ].every((n) => Number.isSafeInteger(n) && n >= 0)
}

function validate(v: CreditStatement, month?: string) {
  const period = /^\d{4}-(0[1-9]|1[012])$/
  if (
    v?.simulated !== true ||
    !period.test(v.period) ||
    !period.test(v.current_period) ||
    v.period !== (month || v.current_period) ||
    !validTotals(v) ||
    ![v.monthly_credits, v.extra_credits, v.entry_count, v.review_count].every(
      (n) => Number.isSafeInteger(n) && n >= 0,
    ) ||
    !Number.isSafeInteger(v.available_point_seconds) ||
    v.available_point_seconds !==
      (v.monthly_credits + v.extra_credits) * 3600 - v.used_point_seconds - v.held_point_seconds ||
    !v.points_per_hour ||
    !Object.values(v.points_per_hour).every((n) => Number.isSafeInteger(n) && n > 0) ||
    !Array.isArray(v.items) ||
    v.items.length > 25 ||
    v.review_count > v.entry_count ||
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

export class GPUCredits {
  constructor(private readonly http: PortalTransport) {}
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
