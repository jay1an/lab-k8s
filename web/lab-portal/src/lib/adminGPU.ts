import type { CreditMember, GPUActivity, LiveNode } from '../api/credits'
import { GiB } from './resourceUnits'

const number = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })
export function cardTime(seconds: number) {
  return seconds < 60 && seconds > 0
    ? number.format(seconds) + ' 卡秒'
    : number.format(seconds / 3600) + ' 卡时'
}

export function deviceMemory(used: number | null, total: number | null) {
  if (used === null || !total || used > total) return '—'
  const current = used > 0 && used < GiB / 100 ? '<0.01' : number.format(used / GiB)
  return current + ' / ' + number.format(total / GiB) + ' GiB'
}

const fresh = (until: string | null, now: number) => until !== null && Date.parse(until) > now

// Inventory, requested devices, device assignment and samples come from
// different collectors. Expiring one must not make another read as zero.
function liveNode(n: LiveNode, now: number) {
  const allocated = fresh(n.allocations_until, now) ? n.allocated : null
  const sampled = fresh(n.sample_until, now)
  const devices = sampled ? n.devices : []
  const complete = sampled && n.complete && devices.length >= n.allocatable
  const assigned =
    complete &&
    allocated !== null &&
    fresh(n.assignment_until, now) &&
    devices.every((d) => d.allocation !== 'unknown') &&
    devices.filter((d) => d.allocation === 'allocated').length === allocated
  return {
    ...n,
    allocated,
    complete,
    devices,
    assigned,
    sample_at: sampled ? n.sample_at : null,
  }
}
export type NodeReading = ReturnType<typeof liveNode>

export function clusterReading(v: GPUActivity, now: number) {
  if (!v.cluster || !fresh(v.cluster.fresh_until, now)) return null
  const nodes = v.cluster.nodes.map((n) => liveNode(n, now))
  const capacity = nodes.reduce((sum, n) => sum + n.allocatable, 0)
  const allocated = nodes.every((n) => n.allocated !== null)
    ? nodes.reduce((sum, n) => sum + (n.allocated ?? 0), 0)
    : null
  const cards = nodes.flatMap((n) => n.devices)
  const complete = cards.length > 0 && nodes.every((n) => n.complete)
  const utilization =
    complete && cards.every((c) => c.utilization_percent !== null)
      ? cards.reduce((sum, c) => sum + (c.utilization_percent ?? 0), 0) / cards.length
      : null
  const memory =
    complete &&
    cards.every(
      (c) =>
        c.memory_total_bytes && c.memory_used_bytes !== null && c.memory_used_bytes <= c.memory_total_bytes,
    )
      ? deviceMemory(
          cards.reduce((sum, c) => sum + (c.memory_used_bytes ?? 0), 0),
          cards.reduce((sum, c) => sum + (c.memory_total_bytes ?? 0), 0),
        )
      : '—'
  return { nodes, capacity, allocated, utilization, memory }
}

export const allowance = (row: CreditMember) => row.monthly_credits + row.extra_credits
export const overBudget = (row: CreditMember) => row.used_point_seconds > allowance(row) * 3600
export const isStudent = (row: CreditMember) =>
  row.academic_role === 'student' || row.academic_role === 'both'

export const usageFilters = {
  all: '全部用量',
  used: '有用量',
  unused: '无记录',
  open: '未结算',
  over: '已超额',
  review: '待核对',
}
export const sortOrders = {
  used: '已用积分从高到低',
  balance: '可用积分从低到高',
  time: '用卡时长从高到低',
  name: '按账号排序',
}
export type UsageFilter = keyof typeof usageFilters
export type SortOrder = keyof typeof sortOrders

function matches(row: CreditMember, filter: UsageFilter) {
  switch (filter) {
    case 'all':
      return true
    case 'used':
      return row.card_seconds > 0
    case 'unused':
      return row.entry_count === 0
    case 'open':
      return row.open_count > 0
    case 'over':
      return overBudget(row)
    case 'review':
      return row.review_count > 0
  }
}

const compare: Record<SortOrder, (a: CreditMember, b: CreditMember) => number> = {
  used: (a, b) => b.used_point_seconds - a.used_point_seconds || b.held_point_seconds - a.held_point_seconds,
  balance: (a, b) => a.available_point_seconds - b.available_point_seconds,
  time: (a, b) => b.card_seconds - a.card_seconds,
  name: (a, b) => a.username.localeCompare(b.username),
}

export function selectMembers(items: CreditMember[], search: string, filter: UsageFilter, order: SortOrder) {
  const term = search.trim().toLowerCase()
  return items
    .filter(
      (r) => matches(r, filter) && [r.display_name, r.username].some((v) => v.toLowerCase().includes(term)),
    )
    .sort((a, b) => compare[order](a, b) || Number(isStudent(b)) - Number(isStudent(a)) || compare.name(a, b))
}

// Add integer counters across the full cohort. Rounding each student's
// statement before summing would erase short experiments.
export function cohortUsage(items: CreditMember[]) {
  const totals = { used: 0, held: 0, training: 0, workspaces: 0, active: 0, over: 0, review: 0, count: 0 }
  for (const row of items) {
    totals.used += row.used_point_seconds
    totals.held += row.held_point_seconds
    totals.training += row.training_card_seconds
    totals.workspaces += row.card_seconds - row.training_card_seconds
    totals.count += row.entry_count
    if (row.card_seconds) totals.active++
    if (overBudget(row)) totals.over++
    totals.review += row.review_count
  }
  return totals
}
