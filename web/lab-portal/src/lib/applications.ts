import { ApiError } from '../api/client'
import type { AccessRequest, CreateRequest } from '../api/types'

/** The same member may be waiting for a workspace and a separate job. */
export type RequestUse = 'workspace' | 'training'

export function requestUse(row: Pick<AccessRequest | CreateRequest, 'gpu_scope'>): RequestUse {
  return row.gpu_scope === 'training' ? 'training' : 'workspace'
}

/** OpenAPI maxLength counts Unicode code points. Leave overlong edits intact
 * so pasted text can be corrected instead of silently losing the last lines. */
export const purposeLimit = 2000
export const decisionLimit = 500

export function textLimit(value: string, max = decisionLimit) {
  const length = Array.from(value.trim()).length
  const excess = Math.max(0, length - max)
  return {
    excess,
    hint: excess ? '超出 ' + excess + ' 个字符，请缩短后再提交。' :
      length >= 0.9 * max ? length + ' / ' + max : undefined,
  }
}

/** Surface a capacity change without discarding a reason or an approval. */
export function extraCapacityConflict(error: unknown) {
  if (!(error instanceof ApiError) || error.status !== 409 || error.details?.reason !== 'gpu_extra_capacity') return ''
  const limit = error.details.max_extra
  if (typeof limit !== 'number' || !Number.isSafeInteger(limit) || limit < 0) return ''
  return limit === 0 ? '基础额度已覆盖该资源池的全部显卡。' : '当前最多可额外申请 ' + limit + ' 张，请调整卡数。'
}
