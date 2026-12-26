import { legacyGpuTemplate, workspaceTemplate } from './workspaceHardware'
import type { Environment, WorkspaceImage } from '../api/environments'

export type WorkspacePool = 'cpu' | 'gpu-standard' | 'gpu-premium'

export const requestPools: Record<WorkspacePool, string> = {
  'gpu-standard': '标准 GPU',
  'gpu-premium': '高级 GPU',
  cpu: 'CPU 工作区',
}

export interface WorkspaceChoice {
  key: string
  value: string
  kind: 'official' | 'personal'
  personalImageId?: string
  pinnedVersionId?: string
  pool: WorkspacePool
  templateSlug: string
  environment: string
  label: string
  gpuTypeIds: string[]
  maxGpuCards: number
  default: boolean
  jupyter: boolean
}

export function poolFromQuery(value: string | null): WorkspacePool {
  return value === 'gpu-standard' || value === 'gpu-premium' ? value : 'cpu'
}

/** Composite identity. The environment alone is not unique across templates. */
export function choiceIdentity(templateSlug: string, environment: string): string {
  return JSON.stringify([templateSlug, environment])
}

function validImage(item: WorkspaceImage): boolean {
  if (!item || typeof item !== 'object') return false
  if (typeof item.template_slug !== 'string' || !item.template_slug) return false
  if (item.pin_version && (item.kind !== 'personal' || !/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(item.template_version_id))) return false
  if (typeof item.template_version_id !== 'string' || !item.template_version_id) return false
  if (item.kind != null && item.kind !== 'official' && item.kind !== 'personal') return false
  if (item.kind === 'personal' && (typeof item.personal_image_id !== 'string' || !item.personal_image_id)) return false
  if (typeof item.environment !== 'string' || !item.environment) return false
  if (typeof item.label !== 'string' || !item.label.trim()) return false
  if (item.pool !== 'cpu' && item.pool !== 'gpu-standard' && item.pool !== 'gpu-premium') return false
  if (typeof item.default !== 'boolean' || typeof item.jupyter !== 'boolean') return false
  if (!Array.isArray(item.gpu_type_ids) || item.gpu_type_ids.some((id) => typeof id !== 'string')) return false
  if (!Number.isInteger(item.max_gpu_cards) || item.max_gpu_cards < 0) return false
  return true
}

/** Keep one row per template/environment; a server default row wins duplicates. */
export function dedupeWorkspaceImages(items: WorkspaceImage[]): WorkspaceImage[] {
  if (!Array.isArray(items)) return []
  const seen = new Map<string, WorkspaceImage>()
  for (const item of items) {
    if (!validImage(item)) continue
    const key = choiceIdentity(item.template_slug, item.environment)
    const previous = seen.get(key)
    if (!previous || (item.default && !previous.default)) seen.set(key, item)
  }
  return [...seen.values()]
}

export function workspaceImageChoices(
  items: WorkspaceImage[],
  pool: WorkspacePool,
  typeId: string,
): WorkspaceChoice[] {
  return dedupeWorkspaceImages(items)
    .filter((item) => item.pool === pool && (pool === 'cpu' || item.gpu_type_ids.includes(typeId)))
    .map((item) => ({
      key: choiceIdentity(item.template_slug, item.environment),
      value: choiceIdentity(item.template_slug, item.environment),
      kind: item.kind === 'personal' ? 'personal' : 'official',
      personalImageId: item.personal_image_id,
      pinnedVersionId: item.pin_version ? item.template_version_id : undefined,
      pool,
      templateSlug: item.template_slug,
      environment: item.environment,
      label: item.label,
      gpuTypeIds: [...item.gpu_type_ids],
      maxGpuCards: item.max_gpu_cards,
      default: item.default,
      jupyter: item.jupyter,
    }))
}

/** Compatibility path for older Nextcloud/portal deployments without the new catalogue. */
export function legacyChoices(
  environments: Environment[],
  pool: WorkspacePool,
  typeId: string,
): WorkspaceChoice[] {
  if (!Array.isArray(environments)) return []
  const seen = new Map<string, { choice: WorkspaceChoice; sort: string }>()
  for (const env of environments) {
    for (const version of env.versions ?? []) {
      if (version.status !== 'published') continue
      const options = version.creation_options?.length
        ? version.creation_options
        : version.gpu_type_ids?.length && version.coder_environment_value
          ? [{
              pool,
              template_slug: version.template_slug ?? (pool === 'gpu-premium' ? 'lab-gpu-premium' : legacyGpuTemplate(typeId)),
              gpu_type_ids: version.gpu_type_ids,
              coder_environment_value: version.coder_environment_value,
              max_gpu_cards: undefined,
            }]
          : []
      for (const option of options) {
        if (option.pool !== pool) continue
        if (pool !== 'cpu' && !option.gpu_type_ids.includes(typeId)) continue
        if (!option.template_slug || !option.coder_environment_value) continue
        const key = choiceIdentity(option.template_slug, option.coder_environment_value)
        const profile = workspaceTemplate(option.template_slug)
        const legacyCards = profile?.pool === option.pool && profile.gpu_type_id === typeId ? profile.legacy_cards : 0
        const maxGpuCards = option.max_gpu_cards ?? legacyCards
        const candidate: WorkspaceChoice = {
          key,
          value: key,
          kind: 'official',
          pool,
          templateSlug: option.template_slug,
          environment: option.coder_environment_value,
          label: env.name,
          gpuTypeIds: [...option.gpu_type_ids],
          maxGpuCards,
          default: false,
          jupyter: false,
        }
        const sort = version.published_at ?? version.created_at ?? ''
        const previous = seen.get(key)
        if (!previous || sort > previous.sort) seen.set(key, { choice: candidate, sort })
      }
    }
  }
  return [...seen.values()].map(({ choice }) => choice)
}

export function buildWorkspaceUrl(choice: WorkspaceChoice, typeId: string, gpuCount: number): string {
  const path = `/templates/${encodeURIComponent(choice.templateSlug)}/workspace`
  const params: string[] = []
  if (choice.pool !== 'cpu') {
    params.push(`param.gpu_type_id=${encodeURIComponent(typeId)}`)
    params.push(`param.gpu_count=${encodeURIComponent(String(gpuCount))}`)
  }
  if (choice.kind === 'personal' && choice.personalImageId) {
    if (choice.pinnedVersionId) params.push(`version=${encodeURIComponent(choice.pinnedVersionId)}`)
    params.push(`param.personal_image_id=${encodeURIComponent(choice.personalImageId)}`)
  } else {
    params.push(`param.environment=${encodeURIComponent(choice.environment)}`)
  }
  return `${path}?${params.join('&')}`
}

const officialParams = ['template', 'environment', 'revision'] as const

export function environmentLaunch(image: WorkspaceImage) {
  const params = new URLSearchParams({ pool: image.pool })
  if (image.kind === 'personal') {
    params.set('personal_image_id', image.personal_image_id ?? '')
  } else {
    params.set('template', image.template_slug)
    params.set('environment', image.environment)
    params.set('revision', image.template_version_id)
  }
  return '/workspaces/new?' + params.toString()
}

export function clearLaunch(params: URLSearchParams) {
  for (const name of officialParams) params.delete(name)
  params.delete('personal_image_id')
}

export function hasLaunch(params: URLSearchParams) {
  return params.has('personal_image_id') || officialParams.some(key => params.has(key))
}

// URL parameters select exactly one server-provided entry. None of the URL
// values are passed to Coder as launch settings.
export function requestedImage(params: URLSearchParams, images: WorkspaceImage[]) {
  const pool = poolFromQuery(params.get('pool'))
  const personal = params.has('personal_image_id')
  const official = officialParams.some(key => params.has(key))
  if (personal === official || ['pool', 'personal_image_id', ...officialParams].some(k => params.getAll(k).length > 1)) return null
  if (params.has('pool') && params.get('pool') !== pool) return null
  const found = images.filter(item => item.pool === pool && (personal
    ? item.kind === 'personal' && item.personal_image_id === params.get('personal_image_id')?.trim()
    : item.kind !== 'personal' && item.template_slug === params.get('template') &&
      item.environment === params.get('environment') && item.template_version_id === params.get('revision')))
  return found.length === 1 ? found[0] : null
}

export function matchesChoice(choice: WorkspaceChoice | null, image: WorkspaceImage | null) {
  if (!choice || !image) return false
  return choice.pool === image.pool && choice.templateSlug === image.template_slug &&
    choice.environment === image.environment && choice.kind === (image.kind ?? 'official') &&
    choice.personalImageId === image.personal_image_id
}
