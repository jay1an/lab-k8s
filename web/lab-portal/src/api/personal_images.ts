export type PersonalImagePool = 'cpu' | 'gpu-standard'
export type PersonalImageSource = 'upload' | 'registry'
export type PersonalImageStatus = 'uploading' | 'checking' | 'pending' | 'preparing' | 'ready' | 'failed' | 'rejected' | 'revoked'

export interface PersonalImageCheck {
  name: string
  ok: boolean
  message: string
}

export interface PersonalImage {
  id: string
  name: string
  pool: PersonalImagePool
  source: PersonalImageSource
  status: string
  visibility: string
  offset: number
  size_bytes: number | null
  created_at: string
  digest?: string
  reason?: string
  jupyter?: boolean
  environment?: string
  allow_public?: boolean
  reference?: string
  chunk_hashes?: string[]
  owner_id?: string
  owner_label?: string
  checks?: PersonalImageCheck[]
}

export interface PersonalImageCapabilities {
  enabled: boolean
  review_enabled?: boolean
  private_only?: boolean
  cpu_only?: boolean
  upload_enabled?: boolean
  chunk_bytes: number
  max_bytes: number
  registries: string[]
}

export interface PersonalImageCreate {
  name: string
  pool: PersonalImagePool
  source: PersonalImageSource
  size_bytes?: number
  reference?: string
  allow_public?: boolean
}

export interface PersonalImageChunkResponse {
  offset: number
}

export type PersonalImageAdminAction = 'approve' | 'reject' | 'publish' | 'revoke'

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
