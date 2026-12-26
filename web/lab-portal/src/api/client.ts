import type { StorageAccess } from './types'
// Typed adapter for the frozen public contract
// (contracts/portal-public.v1.3.openapi.yaml). It never reads or stores the
// Coder session cookie: the browser sends it, the server validates it, and the
// Lab CSRF token returned by GET /me is kept in memory only.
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
  ErrorCode,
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
  ResourceSpec,
  UpdateUser,
  UsageView,
  UserList,
  UserListParams,
} from './types'

export const API_VERSION = '1.1'
export const DEFAULT_API_BASE = '/api/v2/lab/platform'

export type ApiMode = 'live' | 'fixture'

export class ApiError extends Error {
  readonly status: number
  readonly code: ErrorCode | 'NETWORK'
  readonly requestId?: string
  readonly details?: Record<string, unknown>
  readonly retryable: boolean
  /** Parsed JSON body, kept for 409 replay responses and structured details. */
  readonly body: unknown

  constructor(options: {
    status: number
    code: ErrorCode | 'NETWORK'
    message: string
    requestId?: string
    details?: Record<string, unknown>
    retryable?: boolean
    body?: unknown
  }) {
    super(options.message)
    this.name = 'ApiError'
    this.status = options.status
    this.code = options.code
    this.requestId = options.requestId
    this.details = options.details
    this.retryable = options.retryable ?? (options.status === 0 || options.status >= 500)
    this.body = options.body
  }
}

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

type QueryValue = string | number | boolean | null | undefined | Array<string | number>

function buildUrl(base: string, path: string, query?: Record<string, QueryValue>): string {
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost'
  const url = new URL(base.replace(/\/$/, '') + path, origin)
  if (query) {
    for (const [key, raw] of Object.entries(query)) {
      if (raw === undefined || raw === null) continue
      const values = Array.isArray(raw) ? raw : [raw]
      for (const value of values) {
        if (value === '') continue
        url.searchParams.append(key, String(value))
      }
    }
  }
  // Keep same-origin requests relative for the browser; absolute bases are
  // used by the live integration test and need the origin preserved.
  return /^https?:/i.test(base) ? url.toString() : url.pathname + url.search
}

export class LiveApi implements PortalApi {
  readonly mode = 'live' as const
  private csrfToken: string | null = null
  private readonly base: string

  constructor(base: string = DEFAULT_API_BASE) {
    this.base = base
  }

  /** Called by the session bootstrap with the token from GET /me. */
  setCsrfToken(token: string | null): void {
    this.csrfToken = token
  }

  private async request<T>(
    method: 'GET' | 'POST' | 'PATCH' | 'PUT',
    path: string,
    options: {
      query?: Record<string, QueryValue>
      body?: unknown
      rawBody?: BodyInit
      contentType?: string
      extraHeaders?: Record<string, string>
      idempotencyKey?: string
      csrf?: boolean
      sensitive?: boolean
      signal?: AbortSignal
    } = {},
  ): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' }
    Object.assign(headers, options.extraHeaders)
    if (options.rawBody !== undefined) {
      if (options.contentType) headers['Content-Type'] = options.contentType
    } else if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json'
    }
    if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey
    if (options.csrf) {
      if (!this.csrfToken) {
        // Without a CSRF token the server must reject the write. Failing here
        // avoids sending a request that looks authorised but is not.
        throw new ApiError({
          status: 401,
          code: 'UNAUTHENTICATED',
          message: 'Session is not initialised; reload the page to continue.',
          retryable: false,
        })
      }
      headers['X-Lab-CSRF'] = this.csrfToken
    }

    let response: Response
    try {
      response = await fetch(buildUrl(this.base, path, options.query), {
        method,
        credentials: 'include',
        ...(options.sensitive && { mode: 'same-origin' as const, redirect: 'error' as const, cache: 'no-store' as const }),
        headers,
        body: options.rawBody !== undefined ? options.rawBody : options.body === undefined ? undefined : JSON.stringify(options.body),
        signal: options.signal,
      })
    } catch {
      throw new ApiError({
        status: 0,
        code: 'NETWORK',
        message: 'The Lab API could not be reached. Check your connection and try again.',
        retryable: true,
      })
    }

    if (response.status === 204) return undefined as T

    const text = await response.text()
    let payload: unknown = null
    if (text) {
      try {
        payload = JSON.parse(text)
      } catch {
        payload = null
      }
    }

    if (response.ok && payload === null && text.trim() !== '') {
      // A gateway or static server answered instead of the Lab API. Never
      // interpret that as a successful empty payload.
      throw new ApiError({
        status: response.status || 502,
        code: 'UNAVAILABLE',
        message: 'The Lab API returned a non-JSON response. The portal route may not be proxied yet.',
        retryable: true,
      })
    }

    if (!response.ok && payload === null) {
      // Contract errors are JSON. A non-JSON body means the request did not
      // reach the Lab API (static server, gateway mismatch, HTML error page).
      throw new ApiError({
        status: response.status || 502,
        code: 'UNAVAILABLE',
        message: `The Lab API route is unavailable (HTTP ${response.status} without a JSON error body).`,
        retryable: true,
      })
    }

    if (!response.ok) {
      const body = (payload ?? {}) as {
        code?: ErrorCode
        message?: string
        request_id?: string
        details?: Record<string, unknown>
        retryable?: boolean
      }
      throw new ApiError({
        status: response.status,
        code: body.code ?? (response.status >= 500 ? 'UNAVAILABLE' : 'INTERNAL'),
        message: body.message ?? `Request failed with HTTP ${response.status}.`,
        requestId: body.request_id,
        details: body.details,
        retryable: body.retryable,
        body: payload,
      })
    }

    return payload as T
  }

  getMeta(): Promise<Meta> {
    return this.request<Meta>('GET', '/meta')
  }

  getMe(): Promise<Me> {
    return this.request<Me>('GET', '/me')
  }

  getMyUsage(): Promise<UsageView> {
    return this.request<UsageView>('GET', '/me/usage')
  }

  listMyGrants(params: GrantListParams = {}): Promise<GrantList> {
    return this.request<GrantList>('GET', '/me/grants', { query: queryFromParams(params) })
  }

  getStorageAccess(): Promise<StorageAccess> {
    return this.request<StorageAccess>('GET', '/me/storage-access')
  }

  getMyHome(): Promise<Home> {
    return this.request<Home>('GET', '/me/home')
  }

  listPools(): Promise<PoolList> {
    return this.request<PoolList>('GET', '/pools')
  }

  listMyRequests(params: RequestListParams = {}): Promise<RequestList> {
    return this.request<RequestList>('GET', '/requests', { query: queryFromParams(params) })
  }

  createRequest(body: CreateRequest, idempotencyKey: string): Promise<AccessRequest> {
    return this.request<AccessRequest>('POST', '/requests', {
      body,
      idempotencyKey,
      csrf: true,
    })
  }

  getRequest(id: string): Promise<AccessRequest> {
    return this.request<AccessRequest>('GET', `/requests/${encodeURIComponent(id)}`)
  }

  cancelRequest(id: string, reason: string, idempotencyKey: string): Promise<AccessRequest> {
    return this.request<AccessRequest>('POST', `/requests/${encodeURIComponent(id)}/cancel`, {
      body: reason ? { reason } : {},
      idempotencyKey,
      csrf: true,
    })
  }

  adminListRequests(params: AdminRequestListParams = {}): Promise<RequestList> {
    return this.request<RequestList>('GET', '/admin/requests', { query: queryFromParams(params) })
  }

  approveRequest(id: string, body: ApproveRequest, idempotencyKey: string): Promise<ApprovalResult> {
    return this.request<ApprovalResult>('POST', `/admin/requests/${encodeURIComponent(id)}/approve`, {
      body,
      idempotencyKey,
      csrf: true,
    })
  }

  rejectRequest(id: string, reason: string, idempotencyKey: string): Promise<AccessRequest> {
    return this.request<AccessRequest>('POST', `/admin/requests/${encodeURIComponent(id)}/reject`, {
      body: { reason },
      idempotencyKey,
      csrf: true,
    })
  }

  adminListGrants(params: GrantListParams = {}): Promise<GrantList> {
    return this.request<GrantList>('GET', '/admin/grants', { query: queryFromParams(params) })
  }

  /** First phase has no forced-stop path; stop_running is intentionally not sent. */
  revokeGrant(id: string, reason: string, idempotencyKey: string): Promise<Grant> {
    return this.request<Grant>('POST', `/admin/grants/${encodeURIComponent(id)}/revoke`, {
      body: { reason },
      idempotencyKey,
      csrf: true,
    })
  }

  async adminMembers() {
    return memberDirectory(await this.request('GET', '/admin/members'))
  }

  async adminCreateMember(draft: MemberDraft, password: string) {
    const data = await this.request('POST', '/admin/members', {
      body: { ...draft, password }, csrf: true, sensitive: true,
    })
    return creationResult(data, draft)
  }

  async adminStudentServices(id: string, change: StudentChange, key: string) {
    const data = await this.request<{accepted: boolean}>('POST', '/admin/student-services/' + encodeURIComponent(id), {
      body: change, csrf: true, idempotencyKey: key,
    })
    if (data?.accepted !== true) throw new Error('请刷新以核对处理进度')
  }

  async adminSetMemberName(target: CreatedMember, name: string) {
    if (!target.name_revision || target.stage === 'incomplete' ||
      (target.pending_display_name && name !== target.pending_display_name)) throw new Error('请刷新账号后重试。')
    const body: MemberNameChange = { username: target.username, display_name: name, name_revision: target.name_revision }
    const response = await this.request<MemberNameResult>('POST',
      '/admin/members/' + encodeURIComponent(target.request_id) + '/display-name', {
        body, csrf: true, sensitive: true,
      })
    if (response?.display_name !== name || response.name_revision !== target.name_revision + 1) {
      throw new Error('无法确认姓名更新结果。')
    }
  }

  async adminResetMember(target: CreatedMember, password: string) {
    const data = await this.request<{change_required: boolean}>('POST',
      '/admin/members/' + encodeURIComponent(target.request_id) + '/password', {
        body: { username: target.username, password }, csrf: true, sensitive: true,
      })
    if (data?.change_required !== true) throw new Error('无法确认密码重置结果。')
  }

  adminListUsers(params: UserListParams = {}): Promise<UserList> {
    return this.request<UserList>('GET', '/admin/users', { query: queryFromParams(params) })
  }

  adminGetUser(coderUserId: string): Promise<AdminUser> {
    return this.request<AdminUser>('GET', `/admin/users/${encodeURIComponent(coderUserId)}`)
  }

  adminUpdateUser(coderUserId: string, body: UpdateUser, idempotencyKey: string): Promise<AdminUser> {
    return this.request<AdminUser>('PATCH', `/admin/users/${encodeURIComponent(coderUserId)}`, {
      body,
      idempotencyKey,
      csrf: true,
    })
  }

  adminGetHome(coderUserId: string): Promise<Home> {
    return this.request<Home>('GET', `/admin/users/${encodeURIComponent(coderUserId)}/home`)
  }

  async adminStudentSetup(coderUserId: string) {
    return studentSetup(await this.request('GET', `/admin/users/${encodeURIComponent(coderUserId)}/onboarding`))
  }

  async adminEnrollStudent(coderUserId: string, username: string, profile: ProfileKey, idempotencyKey: string) {
    return studentSetup(await this.request('POST', `/admin/users/${encodeURIComponent(coderUserId)}/onboarding`, {
      body: { username, profile }, idempotencyKey, csrf: true,
    }))
  }

  adminProvisionHome(coderUserId: string, requestedBytes: number | null, idempotencyKey: string): Promise<Home> {
    return this.request<Home>('POST', `/admin/users/${encodeURIComponent(coderUserId)}/home`, {
      body: requestedBytes === null ? {} : { requested_bytes: requestedBytes },
      idempotencyKey,
      csrf: true,
    })
  }

  adminListAudit(params: AuditListParams = {}): Promise<AuditList> {
    return this.request<AuditList>('GET', '/admin/audit', { query: queryFromParams(params) })
  }

  getResourceSnapshot(): Promise<ResourceSnapshot> {
    return this.request<ResourceSnapshot>('GET', '/resources/snapshot', { extraHeaders: { 'X-Lab-GPU-Details': '1' } })
  }

  listMyWorkspaces(params: WorkspaceListParams = {}): Promise<WorkspaceList> {
    return this.request<WorkspaceList>('GET', '/workspaces', { query: queryFromParams(params) })
  }

  getWorkspaceConnections(workspaceId: string): Promise<WorkspaceConnections> {
    return this.request<WorkspaceConnections>('GET', `/workspaces/${encodeURIComponent(workspaceId)}/connections`)
  }
  getWorkspaceUsage(workspaceId: string): Promise<WorkspaceRuntimeUsage> {
    return this.request<WorkspaceRuntimeUsage>('GET', `/workspaces/${encodeURIComponent(workspaceId)}/usage`)
  }
  getGpuAuthorizations(): Promise<GPUAuthorizationView> {
    return this.request<GPUAuthorizationView>('GET', '/me/gpu-authorizations')
  }

  listGPUTypes(): Promise<{ items: GPUType[]; tiers?: Record<string, GPUTierAvailability> }> { return this.request('GET', '/gpu-types') }
  listWorkspaceImages(): Promise<{ items: WorkspaceImage[] }> { return this.request('GET', '/workspace-images') }
  trainingCapabilities(): Promise<TrainingCapabilities> { return this.request('GET', '/training/capabilities') }
  listTrainingJobs(params: { limit?: number; cursor?: string } = {}): Promise<TrainingHistory> {
    return this.request('GET', '/training/jobs', { query: queryFromParams(params) })
  }
  getTrainingJob(id: string): Promise<TrainingJob> {
    return this.request('GET', `/training/jobs/${encodeURIComponent(id)}`)
  }
  submitTraining(body: TrainingSpec, idempotencyKey: string): Promise<TrainingJob> {
    return this.request('POST', '/training/jobs', { body, idempotencyKey, csrf: true })
  }
  cancelTraining(id: string, idempotencyKey: string): Promise<TrainingJob> {
    return this.request('POST', `/training/jobs/${encodeURIComponent(id)}/cancel`, { body: {}, idempotencyKey, csrf: true })
  }

  listPersonalImageCapabilities(): Promise<PersonalImageCapabilities> { return this.request('GET', '/personal-images/capabilities') }
  listMyPersonalImages(): Promise<{ items: PersonalImage[] }> { return this.request('GET', '/personal-images') }
  getPersonalImage(id: string): Promise<PersonalImage> { return this.request('GET', `/personal-images/${encodeURIComponent(id)}`) }
  createPersonalImage(body: PersonalImageCreate, idempotencyKey: string): Promise<PersonalImage> {
    return this.request('POST', '/personal-images', { body, idempotencyKey, csrf: true })
  }
  uploadPersonalImageChunk(id: string, offset: number, chunk: Blob, sha256: string, idempotencyKey: string, signal?: AbortSignal): Promise<PersonalImageChunkResponse> {
    return this.request('PUT', `/personal-images/${encodeURIComponent(id)}/chunks`, {
      query: { offset },
      rawBody: chunk,
      contentType: 'application/octet-stream',
      extraHeaders: { 'X-Chunk-SHA256': sha256 },
      idempotencyKey,
      csrf: true,
      signal,
    })
  }
  completePersonalImage(id: string, idempotencyKey: string): Promise<PersonalImage> {
    return this.request('POST', `/personal-images/${encodeURIComponent(id)}/complete`, { body: {}, idempotencyKey, csrf: true })
  }
  retryPersonalImage(id: string, idempotencyKey: string): Promise<PersonalImage> {
    return this.request('POST', `/personal-images/${encodeURIComponent(id)}/retry`, { body: {}, idempotencyKey, csrf: true })
  }
  revokePersonalImage(id: string, idempotencyKey: string): Promise<PersonalImage> {
    return this.request('POST', `/personal-images/${encodeURIComponent(id)}/revoke`, { body: {}, idempotencyKey, csrf: true })
  }
  adminListPersonalImages(): Promise<{ items: PersonalImage[] }> { return this.request('GET', '/admin/personal-images') }
  adminPersonalImageAction(id: string, action: PersonalImageAdminAction, body: { digest: string; reason: string }, idempotencyKey: string): Promise<PersonalImage> {
    return this.request('POST', `/admin/personal-images/${encodeURIComponent(id)}/${action}`, { body, idempotencyKey, csrf: true })
  }
  listEnvironments(): Promise<{ items: Environment[] }> { return this.request('GET', '/environments') }
  getEnvironment(id: string): Promise<Environment> { return this.request('GET', `/environments/${encodeURIComponent(id)}`) }
  listMyImageRequests(): Promise<{ items: ImageRequest[] }> { return this.request('GET', '/image-requests') }
  createImageRequest(body: ImageRequestCreate, idempotencyKey: string): Promise<ImageRequest> {
    return this.request('POST', '/image-requests', { body, idempotencyKey, csrf: true })
  }
  cancelImageRequest(id: string, reason: string, idempotencyKey: string): Promise<ImageRequest> {
    return this.request('POST', `/image-requests/${encodeURIComponent(id)}/cancel`, { body: { reason }, idempotencyKey, csrf: true })
  }
  adminListImageRequests(): Promise<{ items: ImageRequest[] }> { return this.request('GET', '/admin/image-requests') }
  adminReviewImageRequest(id: string, decision: 'approve' | 'reject', reason: string, idempotencyKey: string): Promise<ImageRequest> {
    return this.request('POST', `/admin/image-requests/${encodeURIComponent(id)}/review`, { body: { decision, reason }, idempotencyKey, csrf: true })
  }
  adminProgressImageRequest(id: string, state: 'building' | 'testing' | 'available' | 'failed', reason: string, versionId: string | null, idempotencyKey: string): Promise<ImageRequest> {
    return this.request('POST', `/admin/image-requests/${encodeURIComponent(id)}/progress`, { body: { state, reason, delivered_environment_version_id: versionId ?? undefined }, idempotencyKey, csrf: true })
  }
  adminListEnvironments(): Promise<{ items: Environment[] }> { return this.request('GET', '/admin/environments') }
  adminCreateEnvironment(body: { environment_id: string; name: string; series: string; description?: string }, idempotencyKey: string): Promise<Environment> {
    return this.request('POST', '/admin/environments', { body, idempotencyKey, csrf: true })
  }
  adminCreateEnvironmentVersion(environmentId: string, body: Record<string, unknown>, idempotencyKey: string): Promise<EnvironmentVersion> {
    return this.request('POST', `/admin/environments/${encodeURIComponent(environmentId)}/versions`, { body, idempotencyKey, csrf: true })
  }
  adminPublishEnvironmentVersion(environmentId: string, versionId: string, reason: string, idempotencyKey: string): Promise<EnvironmentVersion> {
    return this.request('POST', `/admin/environments/${encodeURIComponent(environmentId)}/versions/${encodeURIComponent(versionId)}/publish`, { body: { reason }, idempotencyKey, csrf: true })
  }
  adminSetEnvironmentVersionStatus(environmentId: string, versionId: string, status: 'deprecated' | 'revoked', reason: string, idempotencyKey: string): Promise<EnvironmentVersion> {
    return this.request('POST', `/admin/environments/${encodeURIComponent(environmentId)}/versions/${encodeURIComponent(versionId)}/status`, { body: { status, reason }, idempotencyKey, csrf: true })
  }
  getMySSD(): Promise<SSDSpace> { return this.request('GET', '/me/ssd') }
  getMySSDSyncSettings(): Promise<SSDSyncSettings> { return this.request('GET', '/me/ssd/sync-settings') }
  updateMySSDSyncSettings(body: SSDSyncSettingsInput, idempotencyKey: string): Promise<SSDSyncSettings> {
    return this.request('PUT', '/me/ssd/sync-settings', { body, idempotencyKey, csrf: true })
  }
  requestMySSDSync(idempotencyKey: string): Promise<SSDSyncTask> {
    return this.request('POST', '/me/ssd/sync', { idempotencyKey, csrf: true })
  }
  adminGetSSD(coderUserId: string): Promise<SSDSpace> { return this.request('GET', `/admin/users/${encodeURIComponent(coderUserId)}/ssd`) }
  adminSetSSDDesired(coderUserId: string, desiredBytes: number, reason: string, idempotencyKey: string): Promise<SSDSpace> {
    return this.request('PATCH', `/admin/users/${encodeURIComponent(coderUserId)}/ssd`, { body: { desired_bytes: desiredBytes, reason }, idempotencyKey, csrf: true })
  }
  adminProvisionSSD(coderUserId: string, idempotencyKey: string): Promise<SSDTask> {
    return this.request('POST', `/admin/users/${encodeURIComponent(coderUserId)}/ssd/provision`, { idempotencyKey, csrf: true })
  }
  adminListSSDTasks(): Promise<{ items: SSDTask[] }> { return this.request('GET', '/admin/ssd/tasks') }
  getMyHomeBackupSettings(): Promise<HomeBackupSettings> { return this.request('GET', '/me/home/backup-settings') }
  updateMyHomeBackupSettings(body: HomeBackupSettingsInput, idempotencyKey: string): Promise<HomeBackupSettings> {
    return this.request('PUT', '/me/home/backup-settings', { body, idempotencyKey, csrf: true })
  }
  getMyHomeBackupStatus(): Promise<HomeBackupStatus> { return this.request('GET', '/me/home/backups') }
  requestMyHomeBackup(idempotencyKey: string): Promise<HomeBackupTask> {
    return this.request('POST', '/me/home/backups', { idempotencyKey, csrf: true })
  }
}

function queryFromParams(params: object): Record<string, QueryValue> {
  return params as Record<string, QueryValue>
}

/** Runs `fn` and takes a fresh CSRF token when the session expired. */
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
