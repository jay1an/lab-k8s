import source from '../../../../services/lab-policy/internal/model/workspace_templates.json'
import type { WorkspaceImage } from '../api/environments'

// This is a list of reviewed Coder parameter contracts, not available cards.
// For a write, also require a currently published image, quota and a live host.
type Profile = Readonly<(typeof source)[number]>
const name = /^[a-z][a-z0-9-]{2,63}$/
const profiles = new Map<string, Profile>()
for (const entry of source) {
  const { slug, pool, gpu_type_id: type, max_cards: max, legacy_cards: legacy } = entry
  const cpu = pool === 'cpu' && !type && max === 0 && legacy === 0 && !entry.model && !entry.short_model
  const gpu = pool === 'gpu-standard' && name.test(type) && entry.model && entry.short_model &&
    Number.isInteger(max) && max >= 1 && max <= 16 && Number.isInteger(legacy) && legacy >= 0 && legacy <= max
  if (profiles.has(slug) || !name.test(slug) || (!cpu && !gpu)) throw new Error('工作区模板配置无效')
  profiles.set(slug, Object.freeze(entry))
}
if (!profiles.size) throw new Error('缺少工作区模板配置')

export function workspaceTemplate(slug?: string) {
  return profiles.get(slug ?? '')
}

export function isCpuTemplate(slug?: string) {
  return workspaceTemplate(slug)?.pool === 'cpu'
}

export function isGpuTemplate(slug?: string) {
  return workspaceTemplate(slug)?.pool === 'gpu-standard'
}

export function workspaceGpuLabel(slug?: string) {
  return workspaceTemplate(slug)?.short_model || 'GPU'
}

// Old environment records omitted the template name. Never guess across models.
export function legacyGpuTemplate(type: string) {
  const matches = source.filter(p => p.gpu_type_id === type && p.legacy_cards > 0)
  return matches.length === 1 ? matches[0].slug : undefined
}

export function matchesWorkspaceHardware(slug: string, type: string, count: number) {
  const profile = workspaceTemplate(slug)
  if (!profile || !Number.isSafeInteger(count) || type !== profile.gpu_type_id) return false
  return profile.pool === 'cpu' ? count === 0 : count >= 1 && count <= profile.max_cards
}

/** Unsupported templates retain the link to Coder's own creation form. */
export function supportsPortalHardware(image: WorkspaceImage, type: string, count: number) {
  const profile = workspaceTemplate(image.template_slug)
  if (!profile || image.pool !== profile.pool || !matchesWorkspaceHardware(profile.slug, type, count)) return false
  const { gpu_type_ids: types, max_gpu_cards: limit } = image
  if (!Array.isArray(types) || !Number.isSafeInteger(limit) || count > limit || limit > profile.max_cards) return false
  return profile.pool === 'cpu' ? types.length === 0 : types.length === 1 && types[0] === type
}
