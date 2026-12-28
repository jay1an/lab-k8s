// Explicit fixture adapter. It is only instantiated when the URL requests
// `?mode=fixture` (or VITE_PORTAL_MODE=fixture) and the UI shows a permanent
// preview banner. The live adapter never falls back to this data.
import { requestUse } from '../lib/applications'
import { ApiError } from './client'
import { previewEnvironments } from './previewEnvironments'
import type { PortalApi } from './client'
import type {
  AccessRequest,
  AdminRequestListParams,
  AdminUser,
  ApprovalResult,
  ApproveRequest,
  AuditEvent,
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
  RequestStatus,
  ResourceSpec,
  Subject,
  UpdateUser,
  UsageView,
  UserList,
  UserListParams,
} from './types'
import {
  resourceSnapshot,
  workspaceConnections,
  workspaceList,
  type ResourceScenario,
} from './resources-fixtures'
import type { ResourceSnapshot, WorkspaceConnections, WorkspaceList, WorkspaceListParams } from './resources-types'
import type { PersonalImage, PersonalImageAdminAction, PersonalImageCapabilities, PersonalImageCreate } from './personal_images'
import type { ProfileKey, StudentProfile, StudentSetup } from './studentSetup'
import { workspaceBaseCards, workspaceGrantCards, workspacePermissions } from '../lib/pool_access'
import meAdmin from '../fixtures/me/me-admin.json'
import meAdvanced from '../fixtures/me/me-advanced.json'
import meBasic from '../fixtures/me/me-basic.json'
import meGpu from '../fixtures/me/me-gpu.json'
import meOnboarding from '../fixtures/me/me-onboarding.json'

export type Persona = 'basic' | 'gpu' | 'advanced' | 'admin' | 'onboarding'

export const PERSONAS: Persona[] = ['basic', 'gpu', 'advanced', 'admin', 'onboarding']

const CSRF = 'fixture-only-csrf-not-a-real-credential'
// Fixture identifiers are synthetic but still canonical UUIDs with a stable,
// varied prefix so lists and detail pages are distinguishable in previews.
const SUBSTITUTE: Record<string, string> = { g: 'a', r: 'b', w: 'c', a: 'd', e: 'e', f: 'f' }
function fixtureUuid(suffix: string): string {
  const hex = suffix.replace(/[^0-9a-f]/g, (char) => SUBSTITUTE[char] ?? 'f').padStart(12, '0')
  let hash = 0x811c9dc5
  for (const char of suffix) {
    hash ^= char.charCodeAt(0)
    hash = Math.imul(hash, 0x01000193) >>> 0
  }
  const head = hash.toString(16).padStart(8, '0')
  return `${head}-4b7e-4c1a-9f3d-${hex}`
}
const UUID = fixtureUuid

const now = Date.now()
const at = (hoursFromNow: number): string => new Date(now + hoursFromNow * 3_600_000).toISOString()

const defaultSpec = (overrides: Partial<ResourceSpec> = {}): ResourceSpec => ({
  cpu_millicores: 2000,
  memory_bytes: 8 * 1024 ** 3,
  gpu_standard: 0,
  gpu_premium: 0,
  ...overrides,
})

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function sleep(ms = 180): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function fixtureDigest(seed: string): string {
  let state = 2166136261
  let hex = ''
  for (let index = 0; index < 64; index += 1) {
    state = Math.imul(state ^ (seed.charCodeAt(index % seed.length) + index), 16777619) >>> 0
    hex += (state & 15).toString(16)
  }
  return `sha256:${hex}`
}

function fail(status: number, code: ApiError['code'], message: string): never {
  throw new ApiError({ status, code, message, retryable: status >= 500 })
}

interface FixtureState {
  me: Me
  requests: AccessRequest[]
  grants: Grant[]
  users: AdminUser[]
  audit: AuditEvent[]
}

function personaMe(persona: Persona): Me {
  const source = {
    basic: meBasic,
    gpu: meGpu,
    advanced: meAdvanced,
    admin: meAdmin,
    onboarding: meOnboarding,
  }[persona]
  return clone(source as Me)
}

function grantFor(subjectId: string, pool: 'gpu-standard' | 'cpu', spec: ResourceSpec, state: Grant['state'], index: number): Grant {
  return {
    id: UUID(`g${index}`),
    subject_id: subjectId,
    request_id: UUID(`r${index}`),
    spec: { pool, gpu_scope: 'tier_extra', max_spec: spec, max_uses: 1, max_concurrent: 1 },
    state,
    valid_from: at(state === 'SCHEDULED' ? 1 : -1),
    valid_until: at(pool === 'cpu' ? 72 : 6),
    uses_consumed: 0,
    workspace_id: null,
    revoked_at: null,
    revoke_reason: '',
    created_by: UUID('a1'),
    created_at: at(-2),
  }
}

function buildState(persona: Persona): FixtureState {
  const me = personaMe(persona)
  me.csrf_token = CSRF
  const subject = me.subject
  const subjectId = subject.coder_user_id

  // Synthetic usage so the overview exercises used/reserved/remaining rather
  // than showing an all-zero empty account.
  if (subject.tier !== 'basic' || persona === 'admin') {
    me.usage.usage = {
      cpu_millicores: 4000,
      memory_bytes: 16 * 1024 ** 3,
      gpu_standard: subject.tier === 'gpu' ? 1 : 0,
      gpu_premium: 0,
      workspaces: 1,
      scratch_bytes: 0,
      home_bytes: null,
    }
    me.usage.reserved = {
      cpu_millicores: 1000,
      memory_bytes: 4 * 1024 ** 3,
      gpu_standard: 0,
      gpu_premium: 0,
      workspaces: 0,
      scratch_bytes: 0,
      home_bytes: null,
    }
    me.usage.usage_source = 'ledger'
    me.usage.effective = {
      cpu_millicores: Math.max(0, (me.usage.limits.cpu_millicores ?? 0) - 5000),
      memory_bytes: Math.max(0, (me.usage.limits.memory_bytes ?? 0) - 20 * 1024 ** 3),
      gpu_standard: Math.max(0, (me.usage.limits.gpu_standard ?? 0) - 1),
      gpu_premium: me.usage.limits.gpu_premium,
      workspaces: Math.max(0, (me.usage.limits.max_workspaces ?? 0) - 1),
      scratch_bytes: me.usage.limits.scratch_bytes,
      home_bytes: null,
    }
  }

  const grants: Grant[] = []
  if (persona === 'basic') {
    grants.push(grantFor(subjectId, 'gpu-standard', defaultSpec({ gpu_standard: 1 }), 'ACTIVE', 1))
    const expired = grantFor(subjectId, 'gpu-standard', defaultSpec({ gpu_standard: 1 }), 'EXPIRED', 2)
    expired.valid_from = at(-30)
    expired.valid_until = at(-6)
    grants.push(expired)
  }
  if (persona === 'gpu') {
    grants.push(grantFor(subjectId, 'gpu-standard', defaultSpec({ gpu_standard: 2, cpu_millicores: 4000 }), 'ACTIVE', 3))
  }
  if (persona === 'advanced') {
    grants.push(grantFor(subjectId, 'gpu-standard', defaultSpec({ gpu_standard: 2 }), 'SCHEDULED', 4))
  }
  me.grants = clone(grants)

  const requests: AccessRequest[] = []
  if (persona === 'basic') {
    requests.push({
      id: UUID('r10'),
      subject_id: subjectId,
      status: 'PENDING',
      spec: defaultSpec({ gpu_standard: 1 }),
      duration_seconds: 8 * 3600,
      reason: 'Fine-tune a small vision model for the lab demo.',
      pool: 'gpu-standard',
      workspace_id: null,
      grant_id: null,
      created_at: at(-3),
      updated_at: at(-3),
    })
    requests.push({
      id: UUID('r11'),
      subject_id: subjectId,
      status: 'APPROVED',
      spec: defaultSpec(),
      duration_seconds: 24 * 3600,
      reason: 'CPU development workspace for the data pipeline.',
      pool: 'cpu',
      workspace_id: UUID('w1'),
      grant_id: grants[0]?.id ?? null,
      created_at: at(-26),
      updated_at: at(-24),
      decision: { actor_id: UUID('a1'), reason: 'Approved for one day.', decided_at: at(-24) },
    })
  }
  if (persona === 'gpu') {
    requests.push({
      id: UUID('r12'),
      subject_id: subjectId,
      status: 'APPROVED',
      spec: defaultSpec({ gpu_standard: 2, cpu_millicores: 4000 }),
      duration_seconds: 6 * 3600,
      reason: 'Two-GPU evaluation run on the T4 pool.',
      pool: 'gpu-standard',
      workspace_id: UUID('w2'),
      grant_id: grants[0]?.id ?? null,
      created_at: at(-5),
      updated_at: at(-4),
      decision: { actor_id: UUID('a1'), reason: 'Approved.', decided_at: at(-4) },
    })
  }
  if (persona === 'advanced') {
    requests.push({
      id: UUID('r13'),
      subject_id: subjectId,
      status: 'PENDING',
      spec: defaultSpec({ gpu_standard: 2 }),
      duration_seconds: 12 * 3600,
      reason: 'Extended GPU session for a multi-seed experiment.',
      pool: 'gpu-standard',
      workspace_id: null,
      grant_id: null,
      created_at: at(-1),
      updated_at: at(-1),
    })
  }
  if (persona === 'onboarding') {
    requests.push({
      id: UUID('r14'),
      subject_id: subjectId,
      status: 'PENDING',
      spec: defaultSpec({ cpu_millicores: 4000, memory_bytes: 16 * 1024 ** 3 }),
      duration_seconds: 48 * 3600,
      reason: 'First CPU workspace for a new member.',
      pool: 'cpu',
      workspace_id: null,
      grant_id: null,
      created_at: at(-2),
      updated_at: at(-2),
    })
  }

  const users: AdminUser[] = [
    adminUserFromMe(me, grants),
    {
      subject: {
        coder_user_id: UUID('20'),
        username: 'maya.patel',
        display_name: 'Maya Patel',
        tier: 'gpu',
        is_admin: false,
        status: 'active',
      },
      limits: { cpu_millicores: 16000, memory_bytes: 64 * 1024 ** 3, gpu_standard: 2, gpu_premium: 0, max_workspaces: 3, scratch_bytes: 0, home_bytes: 50 * 1024 ** 3 },
      usage: { cpu_millicores: 8000, memory_bytes: 32 * 1024 ** 3, gpu_standard: 1, gpu_premium: 0, workspaces: 1, scratch_bytes: 0, home_bytes: null },
      reserved: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 0, gpu_premium: 0, workspaces: 0, scratch_bytes: 0, home_bytes: null },
      home: readyHome(UUID('20'), 50 * 1024 ** 3),
      grants: [],
    },
    {
      subject: {
        coder_user_id: UUID('21'),
        username: 'ravi.kumar',
        display_name: 'Ravi Kumar',
        tier: 'advanced',
        is_admin: false,
        status: 'active',
      },
      limits: { cpu_millicores: 16000, memory_bytes: 64 * 1024 ** 3, gpu_standard: 4, gpu_premium: 0, max_workspaces: 4, scratch_bytes: 0, home_bytes: 50 * 1024 ** 3 },
      usage: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 0, gpu_premium: 0, workspaces: 0, scratch_bytes: 0, home_bytes: null },
      reserved: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 0, gpu_premium: 0, workspaces: 0, scratch_bytes: 0, home_bytes: null },
      home: {
        coder_user_id: UUID('21'),
        status: 'FAILED',
        quota: { configured: true, hard_limit_bytes: 50 * 1024 ** 3, used_bytes: null, enforce: 'project_quota' },
        last_error: { code: 'STORAGE_UNAVAILABLE', message: 'Storage task failed: export is not ready on the NFS backend.', at: at(-4), retryable: true },
        updated_at: at(-4),
      },
      grants: [],
    },
    {
      subject: {
        coder_user_id: UUID('22'),
        username: 'noah.wong',
        display_name: 'Noah Wong',
        tier: 'basic',
        is_admin: false,
        status: 'suspended',
      },
      limits: { cpu_millicores: 8000, memory_bytes: 32 * 1024 ** 3, gpu_standard: 0, gpu_premium: 0, max_workspaces: 2, scratch_bytes: 0, home_bytes: 10 * 1024 ** 3 },
      usage: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 0, gpu_premium: 0, workspaces: 0, scratch_bytes: 0, home_bytes: null },
      reserved: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 0, gpu_premium: 0, workspaces: 0, scratch_bytes: 0, home_bytes: null },
      home: { coder_user_id: UUID('22'), status: 'NOT_CONFIGURED', quota: { configured: false, hard_limit_bytes: null, used_bytes: null, enforce: 'unknown' }, updated_at: at(-72) },
      grants: [],
    },
  ]

  // Approval queue entries from other members, so the admin screens are useful.
  if (persona === 'admin') {
    // A request owned by the admin, so the queue can demonstrate that
    // self-approval is blocked.
    requests.push({
      id: UUID('r15'),
      subject_id: subjectId,
      status: 'PENDING',
      spec: defaultSpec({ cpu_millicores: 4000 }),
      duration_seconds: 4 * 3600,
      reason: 'Admin test request used to check self-approval handling.',
      pool: 'cpu',
      workspace_id: null,
      grant_id: null,
      created_at: at(-4),
      updated_at: at(-4),
    })
    requests.push(
      {
        id: UUID('r20'),
        subject_id: UUID('20'),
        subject: users[1]!.subject,
        status: 'PENDING',
        spec: defaultSpec({ gpu_standard: 2, cpu_millicores: 4000 }),
        duration_seconds: 12 * 3600,
        reason: 'Run the shared T4 benchmark suite with two GPUs.',
        pool: 'gpu-standard',
        workspace_id: null,
        grant_id: null,
        created_at: at(-6),
        updated_at: at(-6),
      },
      {
        id: UUID('r21'),
        subject_id: UUID('21'),
        subject: users[2]!.subject,
        status: 'PENDING',
        spec: defaultSpec({ gpu_premium: 1, cpu_millicores: 8000 }),
        duration_seconds: 4 * 3600,
        reason: 'Premium GPU trial requested for a latency study.',
        pool: 'gpu-premium',
        workspace_id: null,
        grant_id: null,
        created_at: at(-2),
        updated_at: at(-2),
      },
    )
  }

  const audit: AuditEvent[] = [
    { id: UUID('e1'), action: 'request.create', actor_id: UUID('20'), subject_id: UUID('20'), resource_type: 'request', resource_id: UUID('r20'), decision: 'info', occurred_at: at(-6) },
    { id: UUID('e2'), action: 'request.create', actor_id: UUID('21'), subject_id: UUID('21'), resource_type: 'request', resource_id: UUID('r21'), decision: 'info', occurred_at: at(-2) },
    { id: UUID('e3'), action: 'grant.issue', actor_id: UUID('a1'), subject_id: subjectId, resource_type: 'grant', resource_id: grants[0]?.id ?? UUID('g1'), decision: 'allow', reason: 'Approved the T4 request.', occurred_at: at(-24) },
    { id: UUID('e4'), action: 'home.provision.ready', actor_id: UUID('00000000-0000-0000-0000-000000000000'), subject_id: subjectId, resource_type: 'home', decision: 'info', occurred_at: at(-30) },
    { id: UUID('e5'), action: 'home.provision.fail', actor_id: UUID('00000000-0000-0000-0000-000000000000'), subject_id: UUID('21'), resource_type: 'home', decision: 'deny', reason: 'export is not ready on the NFS backend', occurred_at: at(-4) },
    { id: UUID('e6'), action: 'admission.deny', actor_id: UUID('00000000-0000-0000-0000-000000000000'), subject_id: UUID('22'), resource_type: 'workspace', decision: 'deny', reason: 'HOME_NOT_READY', occurred_at: at(-8) },
    { id: UUID('e7'), action: 'user.tier.update', actor_id: UUID('a1'), subject_id: UUID('20'), resource_type: 'user', decision: 'allow', reason: 'Promoted to gpu after review.', occurred_at: at(-48) },
    { id: UUID('e8'), action: 'reservation.release', actor_id: UUID('00000000-0000-0000-0000-000000000000'), subject_id: UUID('20'), resource_type: 'workspace', decision: 'info', occurred_at: at(-10) },
  ]

  return { me, requests, grants, users, audit }
}

function readyHome(userId: string, bytes: number): Home {
  return {
    coder_user_id: userId,
    status: 'READY',
    quota: { configured: true, hard_limit_bytes: bytes, used_bytes: null, enforce: 'project_quota' },
    updated_at: at(-24),
  }
}

function adminUserFromMe(me: Me, grants: Grant[]): AdminUser {
  return {
    subject: me.subject,
    limits: me.usage.limits,
    usage: me.usage.usage,
    reserved: me.usage.reserved,
    home: me.home,
    grants,
  }
}


const profiles: StudentProfile[] = [
  { key: 'starter', cores: 2, memory_gib: 8, home_gib: 20, workspaces: 1 },
  { key: 'research', cores: 4, memory_gib: 16, home_gib: 50, workspaces: 2 },
]

export function createFixtureApi(persona: Persona, scenario: ResourceScenario = 'fresh'): PortalApi {
  const state = buildState(persona)
  const requestKeys = new Map<string, { payload: string; result: AccessRequest }>()
  const enrolled = new Map<string, ProfileKey>()
  let pending = 0
  let resourceCalls = 0
  let workspaceCalls = 0
  let personalSeq = 0
  const personalRegistries = ['registry.example/public/']
  const personalMaxBytes = 8 * 1024 ** 3
  const ownerId = state.me.subject.coder_user_id
  const ownerLabel = state.me.subject.display_name ?? state.me.subject.username
  const readyCpuId = UUID('pi-ready-cpu-r57')
  const readyGpuId = UUID('pi-ready-gpu-r57')
  const pendingImageId = UUID('pi-pending-cpu-r57')
  const checks = [
    { name: 'archive', ok: true, message: '归档格式可读' },
    { name: 'image', ok: true, message: 'linux/amd64 单镜像' },
    { name: 'startup', ok: true, message: '基础启动检查通过' },
  ]
  const personalImages: PersonalImage[] = [
    {
      id: readyCpuId,
      name: '我的 CPU 镜像',
      pool: 'cpu',
      source: 'upload',
      status: 'ready',
      visibility: 'private',
      offset: 4096,
      size_bytes: 4096,
      created_at: at(-3),
      digest: fixtureDigest('ready-cpu-r57'),
      jupyter: true,
      environment: `pi-${readyCpuId.replace(/-/g, '').toLowerCase()}`,
      allow_public: true,
      owner_id: ownerId,
      owner_label: ownerLabel,
      checks,
    },
    {
      id: readyGpuId,
      name: '我的 T4 镜像',
      pool: 'gpu-standard',
      source: 'registry',
      status: 'ready',
      visibility: 'private',
      offset: 0,
      size_bytes: null,
      created_at: at(-2),
      digest: fixtureDigest('ready-gpu-r57'),
      jupyter: true,
      environment: `pi-${readyGpuId.replace(/-/g, '').toLowerCase()}`,
      allow_public: false,
      reference: 'registry.example/public/demo/t4:1',
      owner_id: ownerId,
      owner_label: ownerLabel,
      checks,
    },
    {
      id: pendingImageId,
      name: '待审核 CPU 镜像',
      pool: 'cpu',
      source: 'upload',
      status: 'pending',
      visibility: 'private',
      offset: 2048,
      size_bytes: 2048,
      created_at: at(-1),
      digest: fixtureDigest('pending-cpu-r57'),
      jupyter: true,
      environment: `pi-${pendingImageId.replace(/-/g, '').toLowerCase()}`,
      allow_public: true,
      owner_id: ownerId,
      owner_label: ownerLabel,
      checks,
    },
  ]
  const personalForList = (item: PersonalImage): PersonalImage => {
    const copy = clone(item)
    delete copy.chunk_hashes
    return copy
  }
  const advancePersonal = (item: PersonalImage, from: string, to: string, delay = 600) => {
    window.setTimeout(() => { if (item.status === from) item.status = to }, delay)
  }

  const nextId = (): string => UUID(`f${String(++pending).padStart(4, '0')}`)

  return {
    mode: 'fixture',
    ...previewEnvironments,

    async getMeta(): Promise<Meta> {
      await sleep(80)
      return {
        service: 'lab-policy',
        contract_version: '1.3.2',
        policy_version: 'fixture-preview',
        build: { commit: 'fixture', built_at: at(-1) },
      }
    },

    async getMe(): Promise<Me> {
      await sleep()
      return clone(state.me)
    },

    async getMyUsage(): Promise<UsageView> {
      await sleep()
      return clone(state.me.usage)
    },

    async listMyGrants(params: GrantListParams = {}): Promise<GrantList> {
      await sleep()
      const items = state.grants.filter((grant) => !params.state?.length || params.state.includes(grant.state))
      return { items: clone(items), next_cursor: null }
    },

    async getMyHome(): Promise<Home> {
      await sleep()
      return clone(state.me.home)
    },

    async listPools(): Promise<PoolList> {
      await sleep()
      return { items: clone(state.me.pools) as Pool[] }
    },

    async listMyRequests(params: RequestListParams = {}): Promise<RequestList> {
      await sleep()
      const items = state.requests
        .filter((request) => request.subject_id === state.me.subject.coder_user_id)
        .filter((request) => !params.status?.length || params.status.includes(request.status))
        .filter((request) => !params.pool || request.pool === params.pool)
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
      return { items: clone(items), next_cursor: null }
    },

    async createRequest(body: CreateRequest, key: string): Promise<AccessRequest> {
      await sleep(260)
      const payload = JSON.stringify(body)
      const replay = requestKeys.get(key)
      if (replay) {
        if (payload !== replay.payload) fail(409, 'IDEMPOTENCY_MISMATCH', '申请内容已更改')
        return clone(replay.result)
      }
      const pool = state.me.pools.find((item) => item.id === body.pool)
      if (!pool) fail(400, 'VALIDATION_FAILED', 'Unknown resource pool.')
      if (pool && !pool.open) fail(409, 'NO_CAPACITY', pool.closed_reason ?? 'This pool is not open.')
      const count = body.gpu_count ?? 1
      const spec = body.gpu_tier
        ? defaultSpec({
            cpu_millicores: 0, memory_bytes: 0,
            gpu_standard: body.gpu_tier === 'standard' ? count : 0,
            gpu_premium: body.gpu_tier === 'premium' ? count : 0,
          })
        : body.spec
      if (!spec) fail(400, 'VALIDATION_FAILED', 'A resource specification is required.')
      const duplicate = state.requests.find(
        (request) =>
          request.subject_id === state.me.subject.coder_user_id &&
          request.status === 'PENDING' &&
          request.pool === body.pool &&
          requestUse(request) === requestUse(body),
      )
      if (duplicate) throw new ApiError({
        status: 409, code: 'CONFLICT', message: '已有待审批申请', body: clone(duplicate),
      })
      const request: AccessRequest = {
        id: nextId(),
        subject_id: state.me.subject.coder_user_id,
        status: 'PENDING',
        spec,
        ...(body.gpu_tier ? { gpu_scope: body.gpu_scope ?? 'tier', gpu_tier: body.gpu_tier } : {}),
        duration_seconds: body.duration_seconds,
        reason: body.reason,
        pool: body.pool,
        workspace_id: null,
        grant_id: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      }
      requestKeys.set(key, {payload, result:clone(request)})
      state.requests.push(request)
      state.audit.unshift({
        id: nextId(),
        action: 'request.create',
        actor_id: state.me.subject.coder_user_id,
        subject_id: state.me.subject.coder_user_id,
        resource_type: 'request',
        resource_id: request.id,
        decision: 'info',
        occurred_at: request.created_at,
      })
      return clone(request)
    },

    async getRequest(id: string): Promise<AccessRequest> {
      await sleep()
      const request = state.requests.find((item) => item.id === id)
      if (!request) fail(404, 'NOT_FOUND', 'Request not found.')
      const isOwner = request.subject_id === state.me.subject.coder_user_id
      if (!isOwner && !state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'You cannot read this request.')
      return clone(request)
    },

    async cancelRequest(id: string, reason: string, _idempotencyKey: string): Promise<AccessRequest> {
      await sleep(220)
      const request = state.requests.find((item) => item.id === id)
      if (!request) fail(404, 'NOT_FOUND', 'Request not found.')
      if (request.subject_id !== state.me.subject.coder_user_id && !state.me.subject.is_admin) {
        fail(403, 'ACCESS_DENIED', 'You cannot cancel this request.')
      }
      if (request.status !== 'PENDING') fail(409, 'CONFLICT', 'Only pending requests can be cancelled.')
      request.status = 'CANCELLED'
      request.updated_at = new Date().toISOString()
      request.decision = { actor_id: state.me.subject.coder_user_id, reason: reason || 'Withdrawn by the requester.', decided_at: request.updated_at }
      state.audit.unshift({
        id: nextId(),
        action: 'request.cancel',
        actor_id: state.me.subject.coder_user_id,
        subject_id: request.subject_id,
        resource_type: 'request',
        resource_id: request.id,
        decision: 'info',
        reason: request.decision.reason,
        occurred_at: request.updated_at,
      })
      return clone(request)
    },

    async adminListRequests(params: AdminRequestListParams = {}): Promise<RequestList> {
      await sleep()
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const statuses: RequestStatus[] = params.status?.length ? params.status : ['PENDING']
      const items = state.requests
        .filter((request) => statuses.includes(request.status))
        .filter((request) => !params.pool || request.pool === params.pool)
        .filter((request) => !params.subject_id || request.subject_id === params.subject_id)
        .sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at))
        .map((request) => {
          const subject = state.users.find((user) => user.subject.coder_user_id === request.subject_id)?.subject
          return { ...request, subject }
        })
      return { items: clone(items), next_cursor: null }
    },

    async approveRequest(id: string, body: ApproveRequest, _idempotencyKey: string): Promise<ApprovalResult> {
      await sleep(280)
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const request = state.requests.find((item) => item.id === id)
      if (!request) fail(404, 'NOT_FOUND', 'Request not found.')
      if (request.status !== 'PENDING') fail(409, 'CONFLICT', 'This request is no longer pending.')
      const grant: Grant = {
        id: nextId(),
        subject_id: request.subject_id,
        request_id: request.id,
        spec: { pool: request.pool ?? 'cpu', max_spec: request.spec, max_uses: 1, max_concurrent: 1 },
        state: Date.parse(body.valid_from) > Date.now() ? 'SCHEDULED' : 'ACTIVE',
        valid_from: body.valid_from,
        valid_until: body.valid_until,
        uses_consumed: 0,
        workspace_id: request.workspace_id ?? null,
        revoked_at: null,
        revoke_reason: '',
        created_by: state.me.subject.coder_user_id,
        created_at: new Date().toISOString(),
      }
      state.grants.push(grant)
      request.status = 'APPROVED'
      request.grant_id = grant.id
      request.updated_at = new Date().toISOString()
      request.decision = { actor_id: state.me.subject.coder_user_id, reason: body.reason, decided_at: request.updated_at }
      state.audit.unshift(
        { id: nextId(), action: 'request.approve', actor_id: state.me.subject.coder_user_id, subject_id: request.subject_id, resource_type: 'request', resource_id: request.id, decision: 'allow', reason: body.reason, occurred_at: request.updated_at },
        { id: nextId(), action: 'grant.issue', actor_id: state.me.subject.coder_user_id, subject_id: request.subject_id, resource_type: 'grant', resource_id: grant.id, decision: 'allow', occurred_at: request.updated_at },
      )
      return { request: clone(request), grant: clone(grant) }
    },

    async rejectRequest(id: string, reason: string, _idempotencyKey: string): Promise<AccessRequest> {
      await sleep(220)
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const request = state.requests.find((item) => item.id === id)
      if (!request) fail(404, 'NOT_FOUND', 'Request not found.')
      if (request.status !== 'PENDING') fail(409, 'CONFLICT', 'This request is no longer pending.')
      request.status = 'REJECTED'
      request.updated_at = new Date().toISOString()
      request.decision = { actor_id: state.me.subject.coder_user_id, reason, decided_at: request.updated_at }
      state.audit.unshift({ id: nextId(), action: 'request.reject', actor_id: state.me.subject.coder_user_id, subject_id: request.subject_id, resource_type: 'request', resource_id: request.id, decision: 'deny', reason, occurred_at: request.updated_at })
      return clone(request)
    },

    async adminListGrants(params: GrantListParams = {}): Promise<GrantList> {
      await sleep()
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const items = state.grants.filter((grant) => !params.state?.length || params.state.includes(grant.state))
      return { items: clone(items), next_cursor: null }
    },

    async revokeGrant(id: string, reason: string, _idempotencyKey: string, trainingId?: string): Promise<Grant> {
      await sleep(240)
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const grant = state.grants.find((item) => item.id === id)
      if (!grant) fail(404, 'NOT_FOUND', 'Grant not found.')
      if (grant.state === 'REVOKED') return clone(grant)
      if (grant.active_training_id !== trainingId) {
        throw new ApiError({
          status: 409, code: 'CONFLICT', message: 'Training changed.', details: { reason: 'grant_training_changed' },
        })
      }
      grant.state = 'REVOKED'
      grant.revoked_at = new Date().toISOString()
      grant.revoke_reason = reason
      state.audit.unshift({ id: nextId(), action: 'grant.revoke', actor_id: state.me.subject.coder_user_id, subject_id: grant.subject_id, resource_type: 'grant', resource_id: grant.id, decision: 'deny', reason, occurred_at: grant.revoked_at })
      return clone(grant)
    },

    async adminListUsers(params: UserListParams = {}): Promise<UserList> {
      await sleep()
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const query = params.q?.trim().toLowerCase()
      const items = state.users
        .filter((user) => !query || user.subject.username.toLowerCase().includes(query) || (user.subject.display_name ?? '').toLowerCase().includes(query))
        .filter((user) => !params.tier || user.subject.tier === params.tier)
        .filter((user) => !params.status || user.subject.status === params.status)
        .sort((a, b) => a.subject.username.localeCompare(b.subject.username))
      return { items: clone(items), next_cursor: null }
    },

    async adminGetUser(coderUserId: string): Promise<AdminUser> {
      await sleep()
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const user = state.users.find((item) => item.subject.coder_user_id === coderUserId)
      if (!user) fail(404, 'NOT_FOUND', 'User not found.')
      return clone({ ...user, grants: state.grants.filter((grant) => grant.subject_id === coderUserId) })
    },

    async adminUpdateUser(coderUserId: string, body: UpdateUser, _idempotencyKey: string): Promise<AdminUser> {
      await sleep(260)
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const user = state.users.find((item) => item.subject.coder_user_id === coderUserId)
      if (!user) fail(404, 'NOT_FOUND', 'User not found.')
      if (body.tier) user.subject.tier = body.tier
      if (body.status) user.subject.status = body.status
      if (body.limits) user.limits = { ...user.limits, ...body.limits }
      state.audit.unshift({ id: nextId(), action: body.limits ? 'user.budget.update' : body.status ? 'user.status.update' : 'user.tier.update', actor_id: state.me.subject.coder_user_id, subject_id: coderUserId, resource_type: 'user', decision: 'allow', reason: body.reason, occurred_at: new Date().toISOString() })
      return clone(user)
    },

    async adminGetHome(coderUserId: string): Promise<Home> {
      await sleep()
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const user = state.users.find((item) => item.subject.coder_user_id === coderUserId)
      if (!user) fail(404, 'NOT_FOUND', 'User not found.')
      return clone(user.home)
    },

    async adminStudentSetup(id): Promise<StudentSetup> {
      const user = await this.adminGetUser(id)
      if (user.subject.status === 'suspended') return { stage: 'blocked', reason: 'suspended' }
      const profile = enrolled.get(id)
      if (profile) return { stage: 'storage', profile }
      if (user.home.status !== 'NOT_CONFIGURED' || user.subject.tier !== 'basic' || user.subject.is_admin) {
        return { stage: 'blocked', reason: 'existing_setup' }
      }
      return { stage: 'available', options: clone(profiles) }
    },

    async adminEnrollStudent(id, username, key): Promise<StudentSetup> {
      const view = await this.adminStudentSetup(id)
      const user = state.users.find(item => item.subject.coder_user_id === id)
      const profile = profiles.find(item => item.key === key)
      if (!user || !profile || view.stage !== 'available' || user.subject.username !== username) {
        fail(409, 'CONFLICT', 'Account changed.')
      }
      user.limits = {
        cpu_millicores: profile.cores * 1000, memory_bytes: profile.memory_gib * 2 ** 30,
        max_workspaces: profile.workspaces, home_bytes: profile.home_gib * 2 ** 30,
        gpu_standard: 0, gpu_premium: 0, scratch_bytes: 0,
      }
      user.home.status = 'PROVISIONING'
      enrolled.set(id, key)
      return { stage: 'storage', profile: key }
    },

    async adminProvisionHome(coderUserId: string, requestedBytes: number | null, _idempotencyKey: string): Promise<Home> {
      await sleep(240)
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const user = state.users.find((item) => item.subject.coder_user_id === coderUserId)
      if (!user) fail(404, 'NOT_FOUND', 'User not found.')
      const bytes = requestedBytes ?? user.limits.home_bytes ?? null
      if (bytes === null) fail(400, 'VALIDATION_FAILED', 'No Home capacity is configured for this user.')
      user.home = {
        coder_user_id: coderUserId,
        status: 'PROVISIONING',
        quota: { configured: true, hard_limit_bytes: bytes, used_bytes: null, enforce: 'project_quota' },
        provision_task_id: nextId(),
        updated_at: new Date().toISOString(),
      }
      state.audit.unshift({ id: nextId(), action: 'home.provision.request', actor_id: state.me.subject.coder_user_id, subject_id: coderUserId, resource_type: 'home', decision: 'info', occurred_at: new Date().toISOString() })
      // Fixture-only simulation of the asynchronous storage task.
      setTimeout(() => {
        if (user.home.status === 'PROVISIONING') {
          user.home = { ...user.home, status: 'READY', last_error: undefined, updated_at: new Date().toISOString() }
        }
      }, 1200)
      return clone(user.home)
    },

    async adminListAudit(params: AuditListParams = {}): Promise<AuditList> {
      await sleep()
      if (!state.me.subject.is_admin) fail(403, 'ACCESS_DENIED', 'Platform Admin permission is required.')
      const items = state.audit
        .filter((event) => !params.action?.length || params.action.includes(event.action))
        .filter((event) => !params.actor_id || event.actor_id === params.actor_id)
        .filter((event) => !params.subject_id || event.subject_id === params.subject_id)
        .sort((a, b) => Date.parse(b.occurred_at) - Date.parse(a.occurred_at))
      return { items: clone(items), next_cursor: null }
    },

    async getResourceSnapshot(): Promise<ResourceSnapshot> {
      await sleep()
      resourceCalls += 1
      if ((scenario === 'failing' || scenario === 'expired-failing') && resourceCalls > 1) {
        fail(503, 'UNAVAILABLE', '演示：资源服务刷新失败。')
      }
      return resourceSnapshot(scenario)
    },

    async getGpuAuthorizations(): Promise<import('./gpu').GPUAuthorizationView> {
      await sleep()
      const pool = 'gpu-standard'
      const { me } = state
      const { active } = workspacePermissions(me, pool)
      const base = workspaceBaseCards(me, pool)
      const used = me.usage.usage.gpu_standard ?? 0
      const reserved = me.usage.reserved.gpu_standard ?? 0
      const extra = Math.max(0, ...active.map(workspaceGrantCards))
      const remaining = Math.max(0, base + extra - used - reserved)
      return {
        items: active.map(g => ({
          grant_id: g.id, state: g.state, pool, valid_from: g.valid_from, valid_until: g.valid_until,
          allowed_cards: workspaceGrantCards(g), used_cards: 0, remaining_cards: workspaceGrantCards(g),
        })),
        account_limit_cards: base,
        account_used_cards: used + reserved,
        account_remaining_cards: Math.max(0, base - used - reserved),
        pools: {
          [pool]: {
            pool,
            direct_eligible: base > 0,
            account_limit_cards: base,
            account_used_cards: used,
            account_reserved_cards: reserved,
            remaining_cards: remaining,
            request_max_cards: remaining,
            base_cards: base,
            extra_cards: extra,
            effective_limit_cards: base + extra,
          },
        },
      }
    },

    async listGPUTypes(): Promise<{ items: import('./environments').GPUType[]; tiers: Record<string, import('./environments').GPUTierAvailability> }> {
      await sleep()
      return {
        items: [
          { type_id: 'tesla-t4-16gb', vendor: 'NVIDIA', product_name: 'Tesla T4', memory_bytes: 16 * 1024 ** 3, visible_memory_bytes: 15 * 1024 ** 3, tier: 'standard', whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: true, total: 4, available: 4, max_single_node: 1 },
        ],
        tiers: {
          standard: { registered_types: 1, capacity_known: true, total: 4, available: 4 },
          premium: { registered_types: 0, capacity_known: false, total: null, available: null },
        },
      }
    },

    async listWorkspaceImages(): Promise<{ items: import('./environments').WorkspaceImage[] }> {
      await sleep()
      return {
        items: [
          {
            template_slug: 'lab-cpu-small',
            template_version_id: '9dac2333',
            environment: 'cpu-dev-diagnostics-r26',
            label: 'CPU 通用',
            pool: 'cpu',
            default: true,
            jupyter: true,
            gpu_type_ids: [],
            max_gpu_cards: 0,
          },
          {
            template_slug: 'lab-cpu-other',
            template_version_id: '9914dd6c-0317-4dff-b499-7da3c4c962b9',
            environment: 'cpu-dev-diagnostics-r26',
            label: 'CPU 第二模板',
            pool: 'cpu',
            default: false,
            jupyter: true,
            gpu_type_ids: [],
            max_gpu_cards: 0,
          },
          {
            template_slug: 'lab-cpu-small',
            template_version_id: '8b4e536d',
            environment: 'cpu-vscode-web-v4-145-2',
            label: 'CPU · VS Code',
            pool: 'cpu',
            default: false,
            jupyter: false,
            gpu_type_ids: [],
            max_gpu_cards: 0,
          },
          {
            template_slug: 'lab-gpu-t4',
            template_version_id: 'c6520313',
            environment: 'gpu-t4-pytorch-r33',
            label: 'GPU · PyTorch',
            pool: 'gpu-standard',
            default: true,
            jupyter: true,
            gpu_type_ids: ['tesla-t4-16gb'],
            max_gpu_cards: 1,
          },
          ...personalImages.filter((item) => item.status === 'ready').map((item) => ({
            template_slug: item.pool === 'cpu' ? 'lab-cpu-small' : 'lab-gpu-t4',
            template_version_id: item.digest ?? item.id,
            environment: item.environment ?? `pi-${item.id.replace(/-/g, '').toLowerCase()}`,
            label: item.name,
            pool: item.pool,
            default: false,
            jupyter: item.jupyter ?? true,
            gpu_type_ids: item.pool === 'gpu-standard' ? ['tesla-t4-16gb'] : [],
            max_gpu_cards: item.pool === 'gpu-standard' ? 1 : 0,
            kind: 'personal' as const,
            personal_image_id: item.id,
            visibility: item.visibility as 'private' | 'public',
          })),
        ],
      }
    },

    async listPersonalImageCapabilities(): Promise<PersonalImageCapabilities> {
      await sleep(80)
      return { enabled: true, chunk_bytes: 8 * 1024 * 1024, max_bytes: personalMaxBytes, registries: [...personalRegistries] }
    },

    async listMyPersonalImages(): Promise<{ items: PersonalImage[] }> {
      await sleep()
      return { items: personalImages.map(personalForList) }
    },

    async getPersonalImage(id: string): Promise<PersonalImage> {
      await sleep()
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      const copy = clone(item)
      if (!(item.status === 'uploading' && item.offset > 0)) delete copy.chunk_hashes
      return copy
    },

    async createPersonalImage(body: PersonalImageCreate): Promise<PersonalImage> {
      await sleep(180)
      const name = body.name?.trim()
      if (!name) fail(400, 'VALIDATION_FAILED', '请填写镜像名称。')
      if (body.pool !== 'cpu' && body.pool !== 'gpu-standard') fail(400, 'VALIDATION_FAILED', '资源池无效。')
      if (body.source !== 'upload' && body.source !== 'registry') fail(400, 'VALIDATION_FAILED', '来源无效。')
      const id = UUID(`pi-${Date.now()}-${++personalSeq}`)
      const created_at = new Date().toISOString()
      const environment = `pi-${id.replace(/-/g, '').toLowerCase()}`
      let item: PersonalImage
      if (body.source === 'upload') {
        if (!Number.isInteger(body.size_bytes) || (body.size_bytes ?? 0) <= 0) fail(400, 'VALIDATION_FAILED', '请选择有效的镜像文件。')
        if ((body.size_bytes ?? 0) > personalMaxBytes) fail(413, 'VALIDATION_FAILED', '文件超过允许的大小。')
        item = {
          id, name, pool: body.pool, source: 'upload', status: 'uploading', visibility: 'private', offset: 0,
          size_bytes: body.size_bytes!, created_at, jupyter: true, environment, allow_public: body.allow_public === true,
          owner_id: ownerId, owner_label: ownerLabel, chunk_hashes: [],
        }
      } else {
        const reference = body.reference?.trim() ?? ''
        if (!reference || reference.includes('://') || /\s|@/.test(reference.replace(/@sha256:[0-9a-f]{64}$/i, ''))) {
          fail(400, 'VALIDATION_FAILED', '请填写允许的公开仓库引用。')
        }
        if (!personalRegistries.some((prefix) => reference.startsWith(prefix))) {
          fail(400, 'VALIDATION_FAILED', '该仓库不在允许列表中。')
        }
        item = {
          id, name, pool: body.pool, source: 'registry', status: 'checking', visibility: 'private', offset: 0,
          size_bytes: null, created_at, digest: fixtureDigest(reference), jupyter: true, environment,
          allow_public: body.allow_public === true, reference, owner_id: ownerId, owner_label: ownerLabel, checks,
        }
        advancePersonal(item, 'checking', 'pending')
      }
      personalImages.unshift(item)
      return personalForList(item)
    },

    async uploadPersonalImageChunk(id: string, offset: number, chunk: Blob, sha256: string, _idempotencyKey: string, signal?: AbortSignal): Promise<{ offset: number }> {
      await sleep(120)
      if (signal?.aborted) throw new DOMException('Upload cancelled', 'AbortError')
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.status !== 'uploading') fail(409, 'CONFLICT', '该镜像已不在上传阶段。')
      if (offset !== item.offset) fail(409, 'CONFLICT', '上传进度已变化，请重新读取。')
      if (!/^[0-9a-f]{64}$/.test(sha256) || chunk.size <= 0) fail(400, 'VALIDATION_FAILED', '分块校验信息无效。')
      if (item.size_bytes != null && offset + chunk.size > item.size_bytes) fail(409, 'CONFLICT', '分块超过文件长度。')
      item.chunk_hashes = [...(item.chunk_hashes ?? []), sha256]
      item.offset = offset + chunk.size
      return { offset: item.offset }
    },

    async completePersonalImage(id: string): Promise<PersonalImage> {
      await sleep(180)
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.status !== 'uploading') fail(409, 'CONFLICT', '该镜像不在上传阶段。')
      if (item.size_bytes == null || item.offset !== item.size_bytes) fail(409, 'CONFLICT', '上传尚未完成。')
      item.digest = fixtureDigest((item.chunk_hashes ?? []).join(':') || item.id)
      item.checks = checks
      delete item.chunk_hashes
      item.status = 'checking'
      advancePersonal(item, 'checking', 'pending')
      return personalForList(item)
    },

    async retryPersonalImage(id: string): Promise<PersonalImage> {
      await sleep(180)
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.status !== 'failed') fail(409, 'CONFLICT', '只有失败的镜像可以重试。')
      item.status = 'checking'
      item.reason = undefined
      advancePersonal(item, 'checking', 'pending')
      return personalForList(item)
    },

    async revokePersonalImage(id: string, _key: string, expectedStatus: string): Promise<PersonalImage> {
      await sleep(140)
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.visibility !== 'private') fail(403, 'ACCESS_DENIED', '只有私有镜像可以由本人撤销。')
      if (item.status !== expectedStatus) fail(409, 'CONFLICT', '镜像状态已变化，请刷新后确认。')
      item.status = 'revoked'
      item.reason = '本人撤销'
      delete item.chunk_hashes
      return personalForList(item)
    },

    async adminListPersonalImages(): Promise<{ items: PersonalImage[] }> {
      await sleep()
      return { items: personalImages.map((item) => ({ ...personalForList(item), owner_id: ownerId, owner_label: ownerLabel, checks: item.checks ?? checks })) }
    },

    async adminPersonalImageAction(id: string, action: PersonalImageAdminAction, body: { digest: string; reason: string }): Promise<PersonalImage> {
      await sleep(160)
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.digest && item.digest !== body.digest) fail(409, 'CONFLICT', '镜像摘要已变化，请刷新后重新确认。')
      if ((action === 'reject' || action === 'revoke') && !body.reason?.trim()) fail(400, 'VALIDATION_FAILED', '请填写原因。')
      if (action === 'approve') {
        if (item.visibility !== 'private') fail(409, 'CONFLICT', '只有私有镜像可以批准。')
        if (item.status !== 'pending') fail(409, 'CONFLICT', '该镜像不在待审核阶段。')
        item.status = 'preparing'
        advancePersonal(item, 'preparing', 'ready')
      } else if (action === 'reject') {
        if (item.status !== 'pending') fail(409, 'CONFLICT', '该镜像不在待审核阶段。')
        item.status = 'rejected'
        item.reason = body.reason.trim()
      } else if (action === 'publish') {
        if (item.status !== 'ready') fail(409, 'CONFLICT', '只有可用镜像可以公开。')
        if (item.allow_public !== true) fail(409, 'CONFLICT', '上传者未同意公开。')
        item.visibility = 'public'
      } else if (action === 'revoke') {
        item.status = 'revoked'
        item.reason = body.reason.trim()
      }
      return personalForList(item)
    },

    async listMyWorkspaces(_params: WorkspaceListParams = {}): Promise<WorkspaceList> {
      await sleep()
      workspaceCalls += 1
      if (scenario === 'session' && workspaceCalls > 1) {
        fail(401, 'UNAUTHENTICATED', '演示：会话已过期。')
      }
      const result = workspaceList(Date.now(), scenario === 'stopped' && workspaceCalls > 1)
      return { ...result, items: result.items.map(item => ({ ...item, owner_id: ownerId })) }
    },

    async getWorkspaceUsage(workspaceId: string): Promise<import('./runtime').WorkspaceRuntimeUsage> {
      await sleep()
      const list = workspaceList()
      const item = list.items.find((workspace) => workspace.id === workspaceId)
      if (!item) fail(404, 'NOT_FOUND', '工作区不存在或不属于当前账号。')
      const first = workspaceId.startsWith('aaaaaaaa')
      return {
        workspace_id: workspaceId,
        owner_id: ownerId,
        build_id: '099270dc-b777-41be-864a-978147d3545c',
        collected_at: new Date().toISOString(),
        cpu: { status: 'fresh', limit_vcpu: 2, usage_vcpu: first ? 0.8 : 0.2, usage_percent_of_limit: first ? 40 : 10 },
        memory: { status: 'fresh', limit_bytes: 4 * 1024 ** 3, used_bytes: first ? 2 * 1024 ** 3 : 512 * 1024 ** 2, usage_includes_cache: true },
        gpus_status: 'none',
        gpus: [],
      }
    },

    async getWorkspaceConnections(workspaceId: string): Promise<WorkspaceConnections> {
      await sleep()
      const list = workspaceList()
      if (!list.items.some((item) => item.id === workspaceId)) {
        fail(404, 'NOT_FOUND', '工作区不存在或不属于当前账号。')
      }
      return workspaceConnections(workspaceId, scenario)
    },
  }
}

export function personaLabel(persona: Persona): string {
  switch (persona) {
    case 'basic':
      return 'Basic Member'
    case 'gpu':
      return 'GPU Member'
    case 'advanced':
      return 'All-Pool Member'
    case 'admin':
      return 'Platform Admin (basic tier)'
    case 'onboarding':
      return 'New member, Home not configured'
  }
}

export type { Subject }
