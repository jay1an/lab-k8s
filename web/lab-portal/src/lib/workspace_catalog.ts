import type { Environment, WorkspaceImage } from '../api/environments'

export type WorkspacePool = 'cpu' | 'gpu-standard' | 'gpu-premium'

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
              template_slug: version.template_slug ?? (pool === 'gpu-premium' ? 'lab-gpu-premium' : 'lab-gpu-t4'),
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
        const legacySingleCard = option.pool === 'gpu-standard' && option.template_slug === 'lab-gpu-t4'
        const maxGpuCards = option.max_gpu_cards ?? (legacySingleCard ? 1 : 0)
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
