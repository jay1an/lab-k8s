import { uuid } from './uuid'
import type { components } from './members-schema'
import { supportedChoice } from './studentCatalog'
import { type PortalTransport } from './transport'

type Schema = components['schemas']
export type ResourceTemplate = Schema['ResourceTemplate']
export type TemplateRef = Schema['ResourceTemplateRef']
export type TemplateSpec = Schema['ResourceTemplateSpec']

export const templateFields = [
  ['cores', 'CPU 核数', 1, 1024],
  ['memory_gib', '内存（GiB）', 1, 16384],
  ['workspaces', '并发工作区数', 1, 100],
  ['home_gib', '个人盘（GiB）', 1, 65536],
  ['monthly_credits', '每月 GPU 积分（模拟）', 0, 1000000],
] as const

const root = '/admin/resource-templates'

export function templateRef(t: TemplateRef): TemplateRef {
  return { id: t.id, revision: t.revision }
}

export function validTemplateRef(t?: TemplateRef): t is TemplateRef {
  return !!t && uuid(t.id) && Number.isSafeInteger(t.revision) && t.revision > 0
}

export function sameTemplate(a?: TemplateRef, b?: TemplateRef) {
  return a?.id === b?.id && a?.revision === b?.revision
}

export function templateGPU(t: TemplateSpec) {
  return { gpus: t.gpus, training: t.training || undefined }
}

export function templateIssue(spec: TemplateSpec) {
  if (
    typeof spec.name !== 'string' ||
    !spec.name.trim() ||
    [...spec.name.trim()].length > 48 ||
    /[\p{Cc}\p{Cf}]/u.test(spec.name)
  )
    return '请填写 1 到 48 个字符的模板名。'
  for (const [key, label, min, max] of templateFields) {
    if (!Number.isSafeInteger(spec[key]) || spec[key] < min || spec[key] > max)
      return label + '应为 ' + min + ' 到 ' + max + ' 的整数。'
  }
  if (typeof spec.training !== 'string' || !supportedChoice(templateGPU(spec)))
    return '请选择可用的 GPU 权限。'
}

function readTemplate(t: ResourceTemplate) {
  if (!validTemplateRef(t) || templateIssue(t)) throw new Error('无法确认资源模板的完整配置。')
  return t
}

export class ResourceTemplates {
  constructor(private readonly http: PortalTransport) {}

  async list() {
    const { items } = await this.http.request<{ items: ResourceTemplate[] }>('GET', root)
    if (!Array.isArray(items) || new Set(items.map((t) => t.id)).size !== items.length)
      throw new Error('请重新读取资源模板。')
    return items.map(readTemplate)
  }

  async save(ref: TemplateRef, spec: TemplateSpec, idempotencyKey: string) {
    const result = readTemplate(
      await this.http.request<ResourceTemplate>('PUT', root + '/' + encodeURIComponent(ref.id), {
        body: { expected_revision: ref.revision, spec },
        idempotencyKey,
      }),
    )
    if (
      result.id !== ref.id ||
      result.revision !== ref.revision + 1 ||
      (Object.keys(spec) as (keyof TemplateSpec)[]).some((k) => spec[k] !== result[k])
    )
      throw new Error('请刷新并核对模板。')
    return result
  }

  async archive(ref: TemplateRef, idempotencyKey: string) {
    const result = await this.http.request<{ archived: true }>(
      'POST',
      root + '/' + encodeURIComponent(ref.id) + '/archive',
      {
        body: { expected_revision: ref.revision },
        idempotencyKey,
      },
    )
    if (result?.archived !== true) throw new Error('请刷新并核对停用结果。')
  }
}
