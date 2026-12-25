// DTO aliases derived from the frozen public contract. The generated schema is
// the single source of truth; this file only gives the application readable
// names, so a contract change fails `npm run build` instead of silently
// drifting from the backend.
import type { components } from './schema'

type Schemas = components['schemas']

export type Meta = Schemas['Meta']
export type Tier = Schemas['Tier']
export type AccountStatus = Schemas['AccountStatus']
export type PoolId = Schemas['PoolId']
export type Pool = Schemas['Pool']
export type RequestStatus = Schemas['RequestStatus']
export type GrantState = Schemas['GrantState']
export type HomeStatus = Schemas['HomeStatus']
export type AuditAction = Schemas['AuditAction']
export type ResourceSpec = Schemas['ResourceSpec']
export type Budget = Schemas['Budget']
export type Usage = Schemas['Usage']
export type UsageView = Schemas['UsageView']
export type Subject = Schemas['Subject']
export type GrantSpec = Schemas['GrantSpec']
export type Grant = Schemas['Grant'] & { used_cards?: number | null; remaining_cards?: number | null }
export type AccessRequest = Schemas['AccessRequest']
export type CreateRequest = Schemas['CreateRequest']
export interface GPULimitChange { pool: string; expected: number; desired: number }
export type ApproveRequest = Schemas["ApproveRequest"] & { gpu_count?: number; gpu_limit_change?: GPULimitChange }
export type ApprovalResult = Schemas['ApprovalResult']
export type HomeQuota = Omit<Schemas['HomeQuota'], 'enforce'> & {
  enforce?: Schemas['HomeQuota']['enforce'] | 'longhorn'
  usage_status?: 'fresh' | 'stale' | 'unavailable'
  usage_observed_at?: string | null
  usage_source?: 'project_quota' | 'filesystem_quota' | 'coder_agent' | string
  requested_bytes?: number | null
}
export interface HomeDiskUsage {
  status: 'fresh' | 'stale' | 'unavailable'
  total_bytes?: number | null
  used_bytes?: number | null
  available_bytes?: number | null
  observed_at?: string | null
  source?: string
}
export interface HomeStorageLocation {
  status?: 'fresh' | 'stale' | 'unavailable'
  kind?: 'longhorn' | 'nfs' | string
  nodes?: Array<{ name?: string; disk_path?: string }>
  observed_at?: string | null
}
type HomeBackend = NonNullable<Schemas['Home']['backend']>
export type Home = Omit<Schemas['Home'], 'quota' | 'backend'> & {
  backend?: Omit<HomeBackend, 'kind'> & { kind?: HomeBackend['kind'] | 'longhorn' }
  quota: HomeQuota
  disk_usage?: HomeDiskUsage
  storage_location?: HomeStorageLocation
}
export type Me = Schemas['Me']
export type RequestList = Schemas['RequestList']
export type GrantList = Schemas['GrantList']
export type AuditEvent = Schemas['AuditEvent']
export type AuditList = Schemas['AuditList']
export type AdminUser = Omit<Schemas['AdminUser'], 'home'> & { home: Home }
export type UserList = Omit<Schemas['UserList'], 'items'> & { items: AdminUser[] }
export type UpdateUser = Schemas['UpdateUser']
export type ApiErrorBody = Schemas['Error']
export type ErrorCode = Schemas['ErrorCode']

export interface PoolList {
  items: Pool[]
}

export interface ListParams {
  limit?: number
  cursor?: string | null
}

export interface RequestListParams extends ListParams {
  status?: RequestStatus[]
  pool?: PoolId
}

export interface GrantListParams extends ListParams {
  state?: GrantState[]
  subject_id?: string
}

export interface AdminRequestListParams extends RequestListParams {
  subject_id?: string
  order?: 'created_at' | '-created_at' | 'updated_at' | '-updated_at'
}

export interface UserListParams extends ListParams {
  q?: string
  tier?: Tier
  status?: AccountStatus
}

export interface AuditListParams extends ListParams {
  actor_id?: string
  subject_id?: string
  action?: AuditAction[]
  from?: string
  to?: string
}

export type StorageAccess = {
  exchange_bytes: number
  cloud_exchange?: boolean
  projects?: boolean
  models: boolean
  datasets: boolean
}
