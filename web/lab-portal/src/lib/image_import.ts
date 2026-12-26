import type {
  PersonalImageCapabilities,
  PersonalImageCreate,
  PersonalImagePool,
  PersonalImageSource,
} from '../api/personal_images'
import { formatBytes } from './format'

export type ImageDraft = {
  name: string
  pool: PersonalImagePool
  source: PersonalImageSource
  allowPublic: boolean
  reference: string
  file: File | null
}

export const emptyImage: ImageDraft = {
  name: '',
  pool: 'cpu',
  source: 'upload',
  allowPublic: false,
  reference: '',
  file: null,
}

const nameEncoder = new TextEncoder()
const fits = (text: string) => text.length <= 100 && nameEncoder.encode(text).length <= 200

function suggested(filename: string) {
  // Preserve ordinary long filenames without splitting an emoji or
  // exceeding either the input's UTF-16 limit or the API's UTF-8 limit.
  let name = ''
  for (const point of filename.replace(/\.tar$/i, '')) {
    if (!fits(name + point)) break
    name += point
  }
  return name
}

export function chooseImageFile(draft: ImageDraft, file: File): ImageDraft {
  const useFilename = !draft.name.trim() || (draft.file && draft.name === suggested(draft.file.name))
  return { ...draft, file, name: useFilename ? suggested(file.name) : draft.name }
}

function allowedReference(reference: string, registries: string[]): boolean {
  if (!reference || reference.includes('://') || /\s/.test(reference)) return false
  if (!registries.some((prefix) => reference.startsWith(prefix))) return false
  return !reference.replace(/@sha256:[0-9a-f]{64}$/i, '').includes('@')
}

export function importRequest(draft: ImageDraft, limits: PersonalImageCapabilities): PersonalImageCreate {
  const { pool, source, file } = draft
  const name = draft.name.trim()
  if (!name) throw new Error('请填写镜像名称。')
  if (!fits(name)) throw new Error('镜像名称太长，请缩短后再导入。')
  if (limits.cpu_only && pool !== 'cpu') throw new Error('当前只能导入 CPU 镜像。')
  const common = { name, pool, source, allow_public: !limits.private_only && draft.allowPublic }
  if (source === 'registry') {
    const reference = draft.reference.trim()
    if (!allowedReference(reference, limits.registries ?? []))
      throw new Error('请填写允许列表中的公开仓库引用。')
    return { ...common, reference }
  }
  if (!file) throw new Error('请选择镜像文件。')
  if (!file.name.toLowerCase().endsWith('.tar')) throw new Error('请选择 Docker save 或 OCI 格式的 .tar 文件。')
  if (!file.size) throw new Error('镜像文件不能为空。')
  if (file.size > limits.max_bytes) throw new Error('文件超过上限 ' + formatBytes(limits.max_bytes) + '。')
  return { ...common, size_bytes: file.size }
}
