// Lab endpoints share one session and transport. See contracts/portal-apis.json.
import type {
  ResourceSnapshot,
  WorkspaceConnections,
  WorkspaceList,
  WorkspaceListParams,
} from './resources-types'
import type { Environment, EnvironmentVersion, ImageRequest, ImageRequestCreate, GPUType, GPUTierAvailability, WorkspaceImage } from './environments'
import type { TrainingHistory, TrainingJob, TrainingCapabilities, TrainingSpec } from './training'
import type { WorkspaceRuntimeUsage } from './runtime'
import type { GPUAuthorizationView } from './gpu'
import { studentSetup, type ProfileKey, type StudentSetup } from './studentSetup'
import type { StudentChange } from './studentServices'
import { creationResult, memberDirectory, type MemberDirectory, type MemberDraft, type CreatedMember, type MemberNameChange, type MemberNameResult } from './members'
import type { SSDSpace, SSDSyncSettings, SSDSyncSettingsInput, SSDSyncTask, SSDTask } from './ssd'
import type { HomeBackupSettings, HomeBackupSettingsInput, HomeBackupStatus, HomeBackupTask } from './home-backup'
import type {
  PersonalImage,
  PersonalImageAdminAction,
  PersonalImageCapabilities,
  PersonalImageChunkResponse,
  PersonalImageCreate,
} from './personal_images'
import type {
  AccessRequest,
  AdminRequestListParams,
  AdminUser,
  ApprovalResult,
  ApproveRequest,
  AuditList,
  AuditListParams,
  CreateRequest,
  Grant,
  GrantList,
  GrantListParams,
  Home,
  Me,
  Meta,
  Pool,
  PoolList,
  RequestList,
  RequestListParams,
  StorageAccess,
  ResourceSpec,
  UpdateUser,
  UsageView,
  UserList,
  UserListParams,
} from './types'

import { ApiError, PortalTransport, type QueryValue } from './transport'
export { ApiError, DEFAULT_API_BASE } from './transport'

export const API_VERSION = '1.1'
export type ApiMode = 'live' | 'fixture'

export interface PortalApi {
  readonly mode: ApiMode
  /** Live implementations bind the Lab CSRF token from GET /me. */
  setCsrfToken?(token: string | null): void
  getMeta(): Promise<Meta>
  getMe(): Promise<Me>
  getMyUsage(): Promise<UsageView>
  listMyGrants(params?: GrantListParams): Promise<GrantList>
  getMyHome(): Promise<Home>
  getStorageAccess?(): Promise<StorageAccess>
  listPools(): Promise<PoolList>
  listMyRequests(params?: RequestListParams): Promise<RequestList>
  createRequest(body: CreateRequest, idempotencyKey: string): Promise<AccessRequest>
  getRequest(id: string): Promise<AccessRequest>
  cancelRequest(id: string, reason: string, idempotencyKey: string): Promise<AccessRequest>
  adminListRequests(params?: AdminRequestListParams): Promise<RequestList>
  approveRequest(id: string, body: ApproveRequest, idempotencyKey: string): Promise<ApprovalResult>
  rejectRequest(id: string, reason: string, idempotencyKey: string): Promise<AccessRequest>
  adminListGrants(params?: GrantListParams): Promise<GrantList>
  /** First phase has no forced-stop path; stop_running is intentionally not sent. */
  revokeGrant(id: string, reason: string, idempotencyKey: string): Promise<Grant>
  adminMembers?(): Promise<MemberDirectory>
  adminStudentServices?(id: string, change: StudentChange, key: string): Promise<void>
  adminCreateMember?(draft: MemberDraft, password: string): Promise<CreatedMember>
  adminSetMemberName?(target: CreatedMember, name: string): Promise<void>
  adminResetMember?(target: CreatedMember, password: string): Promise<void>
  adminListUsers(params?: UserListParams): Promise<UserList>
  adminGetUser(coderUserId: string): Promise<AdminUser>
  adminUpdateUser(coderUserId: string, body: UpdateUser, idempotencyKey: string): Promise<AdminUser>
  adminGetHome(coderUserId: string): Promise<Home>
  adminProvisionHome(coderUserId: string, requestedBytes: number | null, idempotencyKey: string): Promise<Home>
  adminStudentSetup(coderUserId: string): Promise<StudentSetup>
  adminEnrollStudent(coderUserId: string, username: string, profile: ProfileKey, idempotencyKey: string): Promise<StudentSetup>
  adminListAudit(params?: AuditListParams): Promise<AuditList>
  getResourceSnapshot(): Promise<ResourceSnapshot>
  listMyWorkspaces(params?: WorkspaceListParams): Promise<WorkspaceList>
  getWorkspaceConnections(workspaceId: string): Promise<WorkspaceConnections>
  getWorkspaceUsage?(workspaceId: string): Promise<WorkspaceRuntimeUsage>
  getGpuAuthorizations?(): Promise<GPUAuthorizationView>
  listGPUTypes?(): Promise<{ items: GPUType[]; tiers?: Record<string, GPUTierAvailability> }>
  listWorkspaceImages?(): Promise<{ items: WorkspaceImage[] }>
  trainingCapabilities?(): Promise<TrainingCapabilities>
  listTrainingJobs?(params?: { limit?: number; cursor?: string }): Promise<TrainingHistory>
  getTrainingJob?(id: string): Promise<TrainingJob>
  submitTraining?(body: TrainingSpec, idempotencyKey: string): Promise<TrainingJob>
  cancelTraining?(id: string, idempotencyKey: string): Promise<TrainingJob>
  listPersonalImageCapabilities?(): Promise<PersonalImageCapabilities>
  listMyPersonalImages?(): Promise<{ items: PersonalImage[] }>
  getPersonalImage?(id: string): Promise<PersonalImage>
  createPersonalImage?(body: PersonalImageCreate, idempotencyKey: string): Promise<PersonalImage>
  uploadPersonalImageChunk?(id: string, offset: number, chunk: Blob, sha256: string, idempotencyKey: string, signal?: AbortSignal): Promise<PersonalImageChunkResponse>
  completePersonalImage?(id: string, idempotencyKey: string): Promise<PersonalImage>
  retryPersonalImage?(id: string, idempotencyKey: string): Promise<PersonalImage>
  revokePersonalImage?(id: string, idempotencyKey: string): Promise<PersonalImage>
  adminListPersonalImages?(): Promise<{ items: PersonalImage[] }>
  adminPersonalImageAction?(id: string, action: PersonalImageAdminAction, body: { digest: string; reason: string }, idempotencyKey: string): Promise<PersonalImage>
  listEnvironments?(): Promise<{ items: Environment[] }>
  getEnvironment?(id: string): Promise<Environment>
  listMyImageRequests?(): Promise<{ items: ImageRequest[] }>
  createImageRequest?(body: ImageRequestCreate, idempotencyKey: string): Promise<ImageRequest>
  cancelImageRequest?(id: string, reason: string, idempotencyKey: string): Promise<ImageRequest>
  adminListImageRequests?(): Promise<{ items: ImageRequest[] }>
  adminReviewImageRequest?(id: string, decision: 'approve' | 'reject', reason: string, idempotencyKey: string): Promise<ImageRequest>
  adminProgressImageRequest?(id: string, state: 'building' | 'testing' | 'available' | 'failed', reason: string, versionId: string | null, idempotencyKey: string): Promise<ImageRequest>
  adminListEnvironments?(): Promise<{ items: Environment[] }>
  adminCreateEnvironment?(body: { environment_id: string; name: string; series: string; description?: string }, idempotencyKey: string): Promise<Environment>
  adminCreateEnvironmentVersion?(environmentId: string, body: Record<string, unknown>, idempotencyKey: string): Promise<EnvironmentVersion>
  adminPublishEnvironmentVersion?(environmentId: string, versionId: string, reason: string, idempotencyKey: string): Promise<EnvironmentVersion>
  adminSetEnvironmentVersionStatus?(environmentId: string, versionId: string, status: 'deprecated' | 'revoked', reason: string, idempotencyKey: string): Promise<EnvironmentVersion>
  getMySSD?(): Promise<SSDSpace>
  getMySSDSyncSettings?(): Promise<SSDSyncSettings>
  updateMySSDSyncSettings?(body: SSDSyncSettingsInput, idempotencyKey: string): Promise<SSDSyncSettings>
  requestMySSDSync?(idempotencyKey: string): Promise<SSDSyncTask>
  adminGetSSD?(coderUserId: string): Promise<SSDSpace>
  adminSetSSDDesired?(coderUserId: string, desiredBytes: number, reason: string, idempotencyKey: string): Promise<SSDSpace>
  adminProvisionSSD?(coderUserId: string, idempotencyKey: string): Promise<SSDTask>
  adminListSSDTasks?(): Promise<{ items: SSDTask[] }>
  getMyHomeBackupSettings?(): Promise<HomeBackupSettings>
  updateMyHomeBackupSettings?(body: HomeBackupSettingsInput, idempotencyKey: string): Promise<HomeBackupSettings>
  getMyHomeBackupStatus?(): Promise<HomeBackupStatus>
  requestMyHomeBackup?(idempotencyKey: string): Promise<HomeBackupTask>
}

export class LiveApi implements PortalApi {
  readonly mode = 'live' as const
  private readonly http: PortalTransport

  constructor(base?: string) {
    this.http = new PortalTransport(base)
  }

  setCsrfToken(token: string | null): void {
    this.http.setCsrfToken(token)
  }

  getMeta(): Promise<Meta> {
    return this.http.request<Meta>('GET', '/meta')
  }

  getMe(): Promise<Me> {
    return this.http.request<Me>('GET', '/me')
  }

  getMyUsage(): Promise<UsageView> {
    return this.http.request<UsageView>('GET', '/me/usage')
  }

  listMyGrants(params: GrantListParams = {}): Promise<GrantList> {
    return this.http.request<GrantList>('GET', '/me/grants', { query: queryFromParams(params) })
  }

  getStorageAccess(): Promise<StorageAccess> {
    return this.http.request<StorageAccess>('GET', '/me/storage-access')
  }

  getMyHome(): Promise<Home> {
    return this.http.request<Home>('GET', '/me/home')
  }

  listPools(): Promise<PoolList> {
    return this.http.request<PoolList>('GET', '/pools')
  }

  listMyRequests(params: RequestListParams = {}): Promise<RequestList> {
    return this.http.request<RequestList>('GET', '/requests', { query: queryFromParams(params) })
  }

  createRequest(body: CreateRequest, idempotencyKey: string): Promise<AccessRequest> {
    return this.http.request<AccessRequest>('POST', '/requests', {
      body,
      idempotencyKey,
    })
  }

  getRequest(id: string): Promise<AccessRequest> {
    return this.http.request<AccessRequest>('GET', `/requests/${encodeURIComponent(id)}`)
  }

  cancelRequest(id: string, reason: string, idempotencyKey: string): Promise<AccessRequest> {
    return this.http.request<AccessRequest>('POST', `/requests/${encodeURIComponent(id)}/cancel`, {
      body: reason ? { reason } : {},
      idempotencyKey,
    })
  }

  adminListRequests(params: AdminRequestListParams = {}): Promise<RequestList> {
    return this.http.request<RequestList>('GET', '/admin/requests', { query: queryFromParams(params) })
  }

  approveRequest(id: string, body: ApproveRequest, idempotencyKey: string): Promise<ApprovalResult> {
    return this.http.request<ApprovalResult>('POST', `/admin/requests/${encodeURIComponent(id)}/approve`, {
      body,
      idempotencyKey,
    })
  }

  rejectRequest(id: string, reason: string, idempotencyKey: string): Promise<AccessRequest> {
    return this.http.request<AccessRequest>('POST', `/admin/requests/${encodeURIComponent(id)}/reject`, {
      body: { reason },
      idempotencyKey,
    })
  }

  adminListGrants(params: GrantListParams = {}): Promise<GrantList> {
    return this.http.request<GrantList>('GET', '/admin/grants', { query: queryFromParams(params) })
  }

  /** First phase has no forced-stop path; stop_running is intentionally not sent. */
  revokeGrant(id: string, reason: string, idempotencyKey: string): Promise<Grant> {
    return this.http.request<Grant>('POST', `/admin/grants/${encodeURIComponent(id)}/revoke`, {
      body: { reason },
      idempotencyKey,
    })
  }

  async adminMembers() {
    return memberDirectory(await this.http.request('GET', '/admin/members'))
  }

  async adminCreateMember(draft: MemberDraft, password: string) {
    const data = await this.http.request('POST', '/admin/members', {
      body: { ...draft, password }, sensitive: true,
    })
    return creationResult(data, draft)
  }

  async adminStudentServices(id: string, change: StudentChange, key: string) {
    const data = await this.http.request<{accepted: boolean}>('POST', '/admin/student-services/' + encodeURIComponent(id), {
      body: change, idempotencyKey: key,
    })
    if (data?.accepted !== true) throw new Error('请刷新以核对处理进度')
  }

  async adminSetMemberName(target: CreatedMember, name: string) {
    if (!target.name_revision || target.stage === 'incomplete' ||
      (target.pending_display_name && name !== target.pending_display_name)) throw new Error('请刷新账号后重试。')
    const body: MemberNameChange = { username: target.username, display_name: name, name_revision: target.name_revision }
    const response = await this.http.request<MemberNameResult>('POST',
      '/admin/members/' + encodeURIComponent(target.request_id) + '/display-name', {
        body, sensitive: true,
      })
    if (response?.display_name !== name || response.name_revision !== target.name_revision + 1) {
      throw new Error('无法确认姓名更新结果。')
    }
  }

  async adminResetMember(target: CreatedMember, password: string) {
    const data = await this.http.request<{change_required: boolean}>('POST',
      '/admin/members/' + encodeURIComponent(target.request_id) + '/password', {
        body: { username: target.username, password }, sensitive: true,
      })
    if (data?.change_required !== true) throw new Error('无法确认密码重置结果。')
  }

  adminListUsers(params: UserListParams = {}): Promise<UserList> {
    return this.http.request<UserList>('GET', '/admin/users', { query: queryFromParams(params) })
  }

  adminGetUser(coderUserId: string): Promise<AdminUser> {
    return this.http.request<AdminUser>('GET', `/admin/users/${encodeURIComponent(coderUserId)}`)
  }

  adminUpdateUser(coderUserId: string, body: UpdateUser, idempotencyKey: string): Promise<AdminUser> {
    return this.http.request<AdminUser>('PATCH', `/admin/users/${encodeURIComponent(coderUserId)}`, {
      body,
      idempotencyKey,
    })
  }

  adminGetHome(coderUserId: string): Promise<Home> {
    return this.http.request<Home>('GET', `/admin/users/${encodeURIComponent(coderUserId)}/home`)
  }

  async adminStudentSetup(coderUserId: string) {
    return studentSetup(await this.http.request('GET', `/admin/users/${encodeURIComponent(coderUserId)}/onboarding`))
  }

  async adminEnrollStudent(coderUserId: string, username: string, profile: ProfileKey, idempotencyKey: string) {
    return studentSetup(await this.http.request('POST', `/admin/users/${encodeURIComponent(coderUserId)}/onboarding`, {
      body: { username, profile }, idempotencyKey,
    }))
  }

  adminProvisionHome(coderUserId: string, requestedBytes: number | null, idempotencyKey: string): Promise<Home> {
    return this.http.request<Home>('POST', `/admin/users/${encodeURIComponent(coderUserId)}/home`, {
      body: requestedBytes === null ? {} : { requested_bytes: requestedBytes },
      idempotencyKey,
    })
  }

  adminListAudit(params: AuditListParams = {}): Promise<AuditList> {
    return this.http.request<AuditList>('GET', '/admin/audit', { query: queryFromParams(params) })
  }

  getResourceSnapshot(): Promise<ResourceSnapshot> {
    return this.http.request<ResourceSnapshot>('GET', '/resources/snapshot', { extraHeaders: { 'X-Lab-GPU-Details': '1' } })
  }

  listMyWorkspaces(params: WorkspaceListParams = {}): Promise<WorkspaceList> {
    return this.http.request<WorkspaceList>('GET', '/workspaces', { query: queryFromParams(params) })
  }

  getWorkspaceConnections(workspaceId: string): Promise<WorkspaceConnections> {
    return this.http.request<WorkspaceConnections>('GET', `/workspaces/${encodeURIComponent(workspaceId)}/connections`)
  }
  getWorkspaceUsage(workspaceId: string): Promise<WorkspaceRuntimeUsage> {
    return this.http.request<WorkspaceRuntimeUsage>('GET', `/workspaces/${encodeURIComponent(workspaceId)}/usage`)
  }
  getGpuAuthorizations(): Promise<GPUAuthorizationView> {
    return this.http.request<GPUAuthorizationView>('GET', '/me/gpu-authorizations')
  }

  listGPUTypes(): Promise<{ items: GPUType[]; tiers?: Record<string, GPUTierAvailability> }> { return this.http.request('GET', '/gpu-types') }
  listWorkspaceImages(): Promise<{ items: WorkspaceImage[] }> { return this.http.request('GET', '/workspace-images') }
  trainingCapabilities(): Promise<TrainingCapabilities> { return this.http.request('GET', '/training/capabilities') }
  listTrainingJobs(params: { limit?: number; cursor?: string } = {}): Promise<TrainingHistory> {
    return this.http.request('GET', '/training/jobs', { query: queryFromParams(params) })
  }
  getTrainingJob(id: string): Promise<TrainingJob> {
    return this.http.request('GET', `/training/jobs/${encodeURIComponent(id)}`)
  }
  submitTraining(body: TrainingSpec, idempotencyKey: string): Promise<TrainingJob> {
    return this.http.request('POST', '/training/jobs', { body, idempotencyKey })
  }
  cancelTraining(id: string, idempotencyKey: string): Promise<TrainingJob> {
    return this.http.request('POST', `/training/jobs/${encodeURIComponent(id)}/cancel`, { body: {}, idempotencyKey })
  }

  listPersonalImageCapabilities(): Promise<PersonalImageCapabilities> { return this.http.request('GET', '/personal-images/capabilities') }
  listMyPersonalImages(): Promise<{ items: PersonalImage[] }> { return this.http.request('GET', '/personal-images') }
  getPersonalImage(id: string): Promise<PersonalImage> { return this.http.request('GET', `/personal-images/${encodeURIComponent(id)}`) }
  createPersonalImage(body: PersonalImageCreate, idempotencyKey: string): Promise<PersonalImage> {
    return this.http.request('POST', '/personal-images', { body, idempotencyKey })
  }
  uploadPersonalImageChunk(id: string, offset: number, chunk: Blob, sha256: string, idempotencyKey: string, signal?: AbortSignal): Promise<PersonalImageChunkResponse> {
    return this.http.request('PUT', `/personal-images/${encodeURIComponent(id)}/chunks`, {
      query: { offset },
      rawBody: chunk,
      contentType: 'application/octet-stream',
      extraHeaders: { 'X-Chunk-SHA256': sha256 },
      idempotencyKey,
      signal,
    })
  }
  completePersonalImage(id: string, idempotencyKey: string): Promise<PersonalImage> {
    return this.http.request('POST', `/personal-images/${encodeURIComponent(id)}/complete`, { body: {}, idempotencyKey })
  }
  retryPersonalImage(id: string, idempotencyKey: string): Promise<PersonalImage> {
    return this.http.request('POST', `/personal-images/${encodeURIComponent(id)}/retry`, { body: {}, idempotencyKey })
  }
  revokePersonalImage(id: string, idempotencyKey: string): Promise<PersonalImage> {
    return this.http.request('POST', `/personal-images/${encodeURIComponent(id)}/revoke`, { body: {}, idempotencyKey })
  }
  adminListPersonalImages(): Promise<{ items: PersonalImage[] }> { return this.http.request('GET', '/admin/personal-images') }
  adminPersonalImageAction(id: string, action: PersonalImageAdminAction, body: { digest: string; reason: string }, idempotencyKey: string): Promise<PersonalImage> {
    return this.http.request('POST', `/admin/personal-images/${encodeURIComponent(id)}/${action}`, { body, idempotencyKey })
  }
  listEnvironments(): Promise<{ items: Environment[] }> { return this.http.request('GET', '/environments') }
  getEnvironment(id: string): Promise<Environment> { return this.http.request('GET', `/environments/${encodeURIComponent(id)}`) }
  listMyImageRequests(): Promise<{ items: ImageRequest[] }> { return this.http.request('GET', '/image-requests') }
  createImageRequest(body: ImageRequestCreate, idempotencyKey: string): Promise<ImageRequest> {
    return this.http.request('POST', '/image-requests', { body, idempotencyKey })
  }
  cancelImageRequest(id: string, reason: string, idempotencyKey: string): Promise<ImageRequest> {
    return this.http.request('POST', `/image-requests/${encodeURIComponent(id)}/cancel`, { body: { reason }, idempotencyKey })
  }
  adminListImageRequests(): Promise<{ items: ImageRequest[] }> { return this.http.request('GET', '/admin/image-requests') }
  adminReviewImageRequest(id: string, decision: 'approve' | 'reject', reason: string, idempotencyKey: string): Promise<ImageRequest> {
    return this.http.request('POST', `/admin/image-requests/${encodeURIComponent(id)}/review`, { body: { decision, reason }, idempotencyKey })
  }
  adminProgressImageRequest(id: string, state: 'building' | 'testing' | 'available' | 'failed', reason: string, versionId: string | null, idempotencyKey: string): Promise<ImageRequest> {
    return this.http.request('POST', `/admin/image-requests/${encodeURIComponent(id)}/progress`, { body: { state, reason, delivered_environment_version_id: versionId ?? undefined }, idempotencyKey })
  }
  adminListEnvironments(): Promise<{ items: Environment[] }> { return this.http.request('GET', '/admin/environments') }
  adminCreateEnvironment(body: { environment_id: string; name: string; series: string; description?: string }, idempotencyKey: string): Promise<Environment> {
    return this.http.request('POST', '/admin/environments', { body, idempotencyKey })
  }
  adminCreateEnvironmentVersion(environmentId: string, body: Record<string, unknown>, idempotencyKey: string): Promise<EnvironmentVersion> {
    return this.http.request('POST', `/admin/environments/${encodeURIComponent(environmentId)}/versions`, { body, idempotencyKey })
  }
  adminPublishEnvironmentVersion(environmentId: string, versionId: string, reason: string, idempotencyKey: string): Promise<EnvironmentVersion> {
    return this.http.request('POST', `/admin/environments/${encodeURIComponent(environmentId)}/versions/${encodeURIComponent(versionId)}/publish`, { body: { reason }, idempotencyKey })
  }
  adminSetEnvironmentVersionStatus(environmentId: string, versionId: string, status: 'deprecated' | 'revoked', reason: string, idempotencyKey: string): Promise<EnvironmentVersion> {
    return this.http.request('POST', `/admin/environments/${encodeURIComponent(environmentId)}/versions/${encodeURIComponent(versionId)}/status`, { body: { status, reason }, idempotencyKey })
  }
  getMySSD(): Promise<SSDSpace> { return this.http.request('GET', '/me/ssd') }
  getMySSDSyncSettings(): Promise<SSDSyncSettings> { return this.http.request('GET', '/me/ssd/sync-settings') }
  updateMySSDSyncSettings(body: SSDSyncSettingsInput, idempotencyKey: string): Promise<SSDSyncSettings> {
    return this.http.request('PUT', '/me/ssd/sync-settings', { body, idempotencyKey })
  }
  requestMySSDSync(idempotencyKey: string): Promise<SSDSyncTask> {
    return this.http.request('POST', '/me/ssd/sync', { idempotencyKey })
  }
  adminGetSSD(coderUserId: string): Promise<SSDSpace> { return this.http.request('GET', `/admin/users/${encodeURIComponent(coderUserId)}/ssd`) }
  adminSetSSDDesired(coderUserId: string, desiredBytes: number, reason: string, idempotencyKey: string): Promise<SSDSpace> {
    return this.http.request('PATCH', `/admin/users/${encodeURIComponent(coderUserId)}/ssd`, { body: { desired_bytes: desiredBytes, reason }, idempotencyKey })
  }
  adminProvisionSSD(coderUserId: string, idempotencyKey: string): Promise<SSDTask> {
    return this.http.request('POST', `/admin/users/${encodeURIComponent(coderUserId)}/ssd/provision`, { idempotencyKey })
  }
  adminListSSDTasks(): Promise<{ items: SSDTask[] }> { return this.http.request('GET', '/admin/ssd/tasks') }
  getMyHomeBackupSettings(): Promise<HomeBackupSettings> { return this.http.request('GET', '/me/home/backup-settings') }
  updateMyHomeBackupSettings(body: HomeBackupSettingsInput, idempotencyKey: string): Promise<HomeBackupSettings> {
    return this.http.request('PUT', '/me/home/backup-settings', { body, idempotencyKey })
  }
  getMyHomeBackupStatus(): Promise<HomeBackupStatus> { return this.http.request('GET', '/me/home/backups') }
  requestMyHomeBackup(idempotencyKey: string): Promise<HomeBackupTask> {
    return this.http.request('POST', '/me/home/backups', { idempotencyKey })
  }
}

function queryFromParams(params: object): Record<string, QueryValue> {
  return params as Record<string, QueryValue>
}

export function isSessionExpired(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status === 401
}

export function isPermissionDenied(error: unknown): error is ApiError {
  return error instanceof ApiError && (error.status === 403 || error.code === 'ACCESS_DENIED')
}

export function describePoolRequirement(pool: Pool, tier: string): 'direct' | 'approval' | 'closed' {
  if (!pool.open) return 'closed'
  return pool.requires_approval_for.includes(tier as never) ? 'approval' : 'direct'
}

/** Formats a spec for compact display, used by lists and modals. */
export function formatSpec(spec: ResourceSpec | undefined): string {
  if (!spec) return '—'
  const parts = [`${(spec.cpu_millicores / 1000).toFixed(spec.cpu_millicores % 1000 === 0 ? 0 : 1)} vCPU`]
  parts.push(`${(spec.memory_bytes / 1024 ** 3).toFixed(1)} GiB 内存`)
  if (spec.gpu_standard > 0) parts.push(`${spec.gpu_standard} 张标准 GPU`)
  if (spec.gpu_premium > 0) parts.push(`${spec.gpu_premium} 张高性能 GPU`)
  if (spec.scratch_bytes && spec.scratch_bytes > 0) {
    parts.push(`${(spec.scratch_bytes / 1024 ** 3).toFixed(1)} GiB Scratch`)
  }
  return parts.join(' · ')
}
