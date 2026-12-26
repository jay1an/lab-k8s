import type { components, paths } from './images-schema'

type Schema = components['schemas']
type Item = Schema['AdminItem']
export type PersonalImagePool = Schema['Item']['pool']
export type PersonalImageSource = Schema['Item']['source']
export type PersonalImageStatus = Schema['Item']['status']
export type PersonalImageCheck = NonNullable<Item['checks']>[number]

// Older clients can still carry an unresolved registry reference and a
// missing size. Unknown statuses are displayed without offering actions.
export type PersonalImage = Omit<Item, 'size_bytes' | 'allow_public' | 'status' | 'visibility'> & {
  size_bytes: number | null
  allow_public?: boolean
  status: string
  visibility: string
  reference?: string
}
type Capabilities = paths['/personal-images/capabilities']['get']['responses'][200]['content']['application/json']
export type PersonalImageCapabilities = Omit<Capabilities, 'chunk_bytes'> & { chunk_bytes: number }
export type PersonalImageCreate = Omit<Schema['Create'], 'allow_public'> & { allow_public?: boolean }
export type PersonalImageChunkResponse =
  paths['/personal-images/{id}/chunks']['put']['responses'][200]['content']['application/json']
export type PersonalImageAdminAction =
  paths['/admin/personal-images/{id}/{action}']['post']['parameters']['path']['action']

export function personalImageStatusLabel(status: string): string {
  switch (status) {
    case 'uploading': return '上传中'
    case 'checking': return '自动检查中'
    case 'pending': return '待审核'
    case 'preparing': return '节点准备中'
    case 'ready': return '可用'
    case 'failed': return '失败'
    case 'rejected': return '已拒绝'
    case 'revoked': return '已撤销'
    default: return '状态待确认'
  }
}

export function personalImageStatusTone(status: string): 'neutral' | 'info' | 'success' | 'warning' | 'danger' {
  switch (status) {
    case 'uploading': return 'info'
    case 'checking': return 'info'
    case 'pending': return 'warning'
    case 'preparing': return 'info'
    case 'ready': return 'success'
    case 'failed': return 'danger'
    case 'rejected': return 'warning'
    case 'revoked': return 'neutral'
    default: return 'neutral'
  }
}

export function personalImageCanCreate(status: string): boolean {
  return status === 'ready'
}
