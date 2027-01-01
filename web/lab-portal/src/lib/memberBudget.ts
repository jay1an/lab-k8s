import type { AdminUser, Budget, UpdateUser } from '../api/types'
import { homeUsage } from './homeDisk'
import { textLimit } from './applications'
import { copy } from '../i18n/zh'
import { GiB, millicoresPerCpu, quotaGiB, quotaUnits } from './resourceUnits'

const MiB = 2 ** 20
export const quotaFields = [
  ['cpu_millicores', 'CPU 上限（vCPU）', millicoresPerCpu],
  ['memory_bytes', '内存上限（GiB）', GiB],
  ['gpu_standard', '标准 GPU 上限（张）', 1],
  ['gpu_premium', '高级 GPU 上限（张）', 1],
  ['max_workspaces', '并发工作区数', 1],
  ['home_bytes', '个人磁盘容量（GiB）', GiB],
] as const
export type LimitKey = (typeof quotaFields)[number][0]
export function quotaText(budget: Budget, field: LimitKey, scale: number) {
  const value = budget[field]
  return value == null ? '' : String(scale === GiB ? quotaGiB(value) : value / scale)
}
export function memberSettings(user: AdminUser) {
  return {
    credits: user.monthly_credits == null ? '' : String(user.monthly_credits),
    status: user.subject.status,
    training: user.training_access?.mode,
    limits: Object.fromEntries(
      quotaFields.map(([key, , scale]) => [key, quotaText(user.limits, key, scale)]),
    ) as Record<LimitKey, string>,
  }
}

export type MemberSettings = ReturnType<typeof memberSettings>

export function memberPatch(user: AdminUser, draft: MemberSettings, reason: string): UpdateUser {
  if (!reason.trim()) throw new Error('请填写变更原因。')
  if (textLimit(reason).excess) throw new Error('变更原因过长，请缩短后再提交。')
  if (!user.settings_revision) throw new Error('请刷新成员设置后再保存。')
  const patch: UpdateUser = { expected_revision: user.settings_revision, reason: reason.trim() }
  if (draft.status !== user.subject.status) patch.status = draft.status
  if (draft.training !== user.training_access?.mode) {
    const revision = user.training_access?.revision
    if (!revision || !draft.training || user.gpu_access_managed) throw new Error('请刷新后再确认训练权限。')
    patch.training = { mode: draft.training, revision }
  }
  if (draft.credits !== memberSettings(user).credits) {
    const credits = Number(draft.credits)
    if (!draft.credits.trim() || !Number.isSafeInteger(credits) || credits < 0 || credits > 1_000_000)
      throw new Error('每月模拟积分须为 0 至 100 万的整数。')
    if (credits !== user.monthly_credits) patch.monthly_credits = credits
  }
  // A disk target is also an explicit retry of a failed resize. Do not
  // include it (or any other quota) unless the administrator edited it.
  const limits: Budget = {}
  for (const [key, label, scale] of quotaFields) {
    const text = draft.limits[key].trim()
    if (text === quotaText(user.limits, key, scale)) continue
    const value = quotaUnits(text, scale)
    if (value < 0 || !Number.isSafeInteger(value) || (scale === 1 && value > 2147483647)) {
      throw new Error(label + (scale === 1 ? '须为 0 至 2147483647 之间的整数。' : '的数值或精度无效。'))
    }
    if (key === 'home_bytes') {
      if (value % MiB !== 0) throw new Error('个人磁盘容量需精确到整 MiB，例如 1.5 GiB。')
      if (user.home.status !== 'NOT_CONFIGURED' && value === 0) throw new Error(copy.admin.homeCannotUnset)
      const sample = homeUsage(user.home.disk_usage, user.home.quota)
      const used = sample?.status === 'fresh' ? sample.used : user.home.quota.used_bytes
      if (used != null && value < used) throw new Error(copy.admin.homeBelowUsed)
      const { backend, quota, storage_location: location } = user.home
      const growOnly =
        backend?.kind === 'longhorn' || location?.kind === 'longhorn' || quota.enforce === 'longhorn'
      const minimum = Math.max(quota.hard_limit_bytes ?? 0, quota.requested_bytes ?? 0)
      if (growOnly && value < minimum) throw new Error(copy.admin.homeGrowOnly)
    }
    const next = text ? value : null
    if (next !== (user.limits[key] ?? null)) {
      limits[key] = next
      patch.limits = limits
    }
  }
  if (patch.monthly_credits == null && !patch.status && !patch.training && !patch.limits) throw new Error('当前设置没有变化。')
  return patch
}

// Reuse a draft only when its author edited different quotas. Account status,
// identity and authority changes always require an explicit new review.
export function compareEdits(base: AdminUser, latest: AdminUser, draft: MemberSettings) {
  const old = memberSettings(base)
  const next = memberSettings(latest)
  const changes: string[] = []
  const identityChanged =
    base.subject.coder_user_id !== latest.subject.coder_user_id ||
    base.subject.username !== latest.subject.username ||
    base.subject.is_admin !== latest.subject.is_admin ||
    !!base.gpu_access_managed !== !!latest.gpu_access_managed
  if (identityChanged) changes.push('账号或权限已变更')
  if (old.status !== next.status) changes.push(next.status === 'active' ? '门户账号已恢复' : '门户账号已停用')
  if (old.training !== next.training || base.training_access?.revision !== latest.training_access?.revision)
    changes.push('独立训练权限已变更')
  let safe = !changes.length && draft.status === old.status && old.training === draft.training
  let modified = false
  const merged = { ...next, limits: { ...next.limits } }
  if (old.credits !== next.credits) changes.push('每月模拟积分　' + old.credits + ' → ' + next.credits)
  if (old.credits !== draft.credits) {
    if (old.credits !== next.credits) safe = false
    merged.credits = draft.credits
    modified = true
  }
  for (const [key, label] of quotaFields) {
    const updated = next.limits[key] !== old.limits[key]
    if (updated)
      changes.push(label + '　' + (old.limits[key] || '未配置') + ' → ' + (next.limits[key] || '未配置'))
    if (draft.limits[key] === old.limits[key]) continue
    if (updated || (latest.gpu_access_managed && key.startsWith('gpu_'))) safe = false
    merged.limits[key] = draft.limits[key]
    modified = true
  }
  if (base.limits.scratch_bytes !== latest.limits.scratch_bytes) changes.push('临时盘额度已调整')
  return { changes, merged: safe && modified && changes.length ? merged : undefined }
}
