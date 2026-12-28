import { requestUse } from '../../lib/applications'
import { ApiError } from '../client'
import type {
  AccessRequest,
  AdminRequestListParams,
  ApprovalResult,
  ApproveRequest,
  CreateRequest,
  Grant,
  GrantList,
  GrantListParams,
  RequestList,
  RequestListParams,
  RequestStatus,
} from '../types'
import { TIER_USES, grantsFor, clone, defaultSpec, fail, requireAdmin, sleep } from './shared'
import type { PortalApi } from '../client'
import type { PreviewState } from './shared'

// Project the approval the student will see. Keep the original request intact
// so a reviewer can compare the requested and approved card counts.
function approvedGrant(request: AccessRequest, body: ApproveRequest, actor: string, nextId: () => string): Grant {
  if (actor === request.subject_id)
    throw new ApiError({
      status: 403,
      code: 'ACCESS_DENIED',
      message: 'Administrators cannot approve their own request.',
      details: { reason: 'self_approval' },
    })
  const from = Date.parse(body.valid_from)
  const until = Date.parse(body.valid_until)
  const scope = request.gpu_scope
  const training = scope === 'training'
  const requested = (request.spec.gpu_standard ?? 0) + (request.spec.gpu_premium ?? 0)
  const count = body.gpu_count ?? requested
  if (!Number.isFinite(from) || !Number.isFinite(until) || until <= from || until <= Date.now()) {
    fail(400, 'VALIDATION_FAILED', 'Invalid validity window.')
  }
  if (!Number.isSafeInteger(count) || count > requested || count < 0 || (requested > 0 && count === 0)) {
    fail(400, 'VALIDATION_FAILED', 'Invalid approved card count.')
  }
  const seconds = body.run_seconds ?? 0
  if (training) {
    if (
      !Number.isSafeInteger(seconds) ||
      seconds < 60 ||
      seconds > request.duration_seconds ||
      until - from > 24 * 3600_000
    ) {
      fail(400, 'VALIDATION_FAILED', 'Invalid training duration.')
    }
  } else if (seconds !== 0) {
    fail(400, 'VALIDATION_FAILED', 'Only training grants have a run budget.')
  }
  const tiered = scope === 'tier' || scope === 'tier_extra'
  const approved = { ...request.spec }
  if (request.pool === 'gpu-standard') approved.gpu_standard = count
  if (request.pool === 'gpu-premium') approved.gpu_premium = count
  const end = training ? until : Math.min(until, from + request.duration_seconds * 1000)
  return {
    id: nextId(),
    subject_id: request.subject_id,
    request_id: request.id,
    spec: {
      pool: request.pool ?? 'cpu',
      max_spec: approved,
      max_uses: tiered ? TIER_USES : 1,
      max_concurrent: tiered ? count : 1,
      ...(scope ? { gpu_scope: scope } : {}),
      ...(request.gpu_tier ? { gpu_tier: request.gpu_tier } : {}),
    },
    ...(training ? { run_seconds: seconds } : {}),
    state: from > Date.now() ? 'SCHEDULED' : 'ACTIVE',
    valid_from: body.valid_from,
    valid_until: new Date(end).toISOString(),
    uses_consumed: 0,
    workspace_id: request.workspace_id ?? null,
    revoked_at: null,
    revoke_reason: '',
    created_by: actor,
    created_at: new Date().toISOString(),
  }
}

export function approvalApi(state: PreviewState, nextId: () => string) {
  const requestKeys = new Map<string, { payload: string; result: AccessRequest }>()

  return {
    async listMyGrants(params: GrantListParams = {}): Promise<GrantList> {
      await sleep()
      const items = grantsFor(state, state.me.subject.coder_user_id).filter(
        (grant) => !params.state?.length || params.state.includes(grant.state),
      )
      return { items: clone(items), next_cursor: null }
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
            cpu_millicores: 0,
            memory_bytes: 0,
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
      if (duplicate)
        throw new ApiError({
          status: 409,
          code: 'CONFLICT',
          message: '已有待审批申请',
          body: clone(duplicate),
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
      requestKeys.set(key, { payload, result: clone(request) })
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
      request.decision = {
        actor_id: state.me.subject.coder_user_id,
        reason: reason || 'Withdrawn by the requester.',
        decided_at: request.updated_at,
      }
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
      requireAdmin(state)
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
      requireAdmin(state)
      const request = state.requests.find((item) => item.id === id)
      if (!request) fail(404, 'NOT_FOUND', 'Request not found.')
      if (request.status !== 'PENDING') fail(409, 'CONFLICT', 'This request is no longer pending.')
      const grant = approvedGrant(request, body, state.me.subject.coder_user_id, nextId)
      state.grants.push(grant)
      request.status = 'APPROVED'
      request.grant_id = grant.id
      request.updated_at = new Date().toISOString()
      request.decision = {
        actor_id: state.me.subject.coder_user_id,
        reason: body.reason,
        decided_at: request.updated_at,
      }
      state.audit.unshift(
        {
          id: nextId(),
          action: 'request.approve',
          actor_id: state.me.subject.coder_user_id,
          subject_id: request.subject_id,
          resource_type: 'request',
          resource_id: request.id,
          decision: 'allow',
          reason: body.reason,
          occurred_at: request.updated_at,
        },
        {
          id: nextId(),
          action: 'grant.issue',
          actor_id: state.me.subject.coder_user_id,
          subject_id: request.subject_id,
          resource_type: 'grant',
          resource_id: grant.id,
          decision: 'allow',
          occurred_at: request.updated_at,
        },
      )
      return { request: clone(request), grant: clone(grant) }
    },

    async rejectRequest(id: string, reason: string, _idempotencyKey: string): Promise<AccessRequest> {
      await sleep(220)
      requireAdmin(state)
      const request = state.requests.find((item) => item.id === id)
      if (!request) fail(404, 'NOT_FOUND', 'Request not found.')
      if (request.status !== 'PENDING') fail(409, 'CONFLICT', 'This request is no longer pending.')
      request.status = 'REJECTED'
      request.updated_at = new Date().toISOString()
      request.decision = { actor_id: state.me.subject.coder_user_id, reason, decided_at: request.updated_at }
      state.audit.unshift({
        id: nextId(),
        action: 'request.reject',
        actor_id: state.me.subject.coder_user_id,
        subject_id: request.subject_id,
        resource_type: 'request',
        resource_id: request.id,
        decision: 'deny',
        reason,
        occurred_at: request.updated_at,
      })
      return clone(request)
    },

    async adminListGrants(params: GrantListParams = {}): Promise<GrantList> {
      await sleep()
      requireAdmin(state)
      const items = grantsFor(state, params.subject_id).filter(
        (grant) => !params.state?.length || params.state.includes(grant.state),
      )
      return { items: clone(items), next_cursor: null }
    },

    async revokeGrant(id: string, reason: string, _idempotencyKey: string, trainingId?: string): Promise<Grant> {
      await sleep(240)
      requireAdmin(state)
      const grant = state.grants.find((item) => item.id === id)
      if (!grant) fail(404, 'NOT_FOUND', 'Grant not found.')
      if (grant.state === 'REVOKED') return clone(grant)
      if (grant.active_training_id !== trainingId) {
        throw new ApiError({
          status: 409,
          code: 'CONFLICT',
          message: 'Training changed.',
          details: { reason: 'grant_training_changed' },
        })
      }
      grant.state = 'REVOKED'
      grant.revoked_at = new Date().toISOString()
      grant.revoke_reason = reason
      state.audit.unshift({
        id: nextId(),
        action: 'grant.revoke',
        actor_id: state.me.subject.coder_user_id,
        subject_id: grant.subject_id,
        resource_type: 'grant',
        resource_id: grant.id,
        decision: 'deny',
        reason,
        occurred_at: grant.revoked_at,
      })
      return clone(grant)
    },
  } satisfies Partial<PortalApi>
}
