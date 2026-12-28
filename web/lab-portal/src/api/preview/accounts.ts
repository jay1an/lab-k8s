import type {
  AdminUser,
  AuditList,
  AuditListParams,
  Home,
  Me,
  Meta,
  Pool,
  PoolList,
  UpdateUser,
  UsageView,
  UserList,
  UserListParams,
} from '../types'
import type { ProfileKey, StudentProfile, StudentSetup } from '../studentSetup'
import { grantsFor, at, clone, fail, requireAdmin, sleep } from './shared'
import type { PortalApi } from '../client'
import type { PreviewState } from './shared'

const profiles: StudentProfile[] = [
  { key: 'starter', cores: 2, memory_gib: 8, home_gib: 20, workspaces: 1 },
  { key: 'research', cores: 4, memory_gib: 16, home_gib: 50, workspaces: 2 },
]

export function accountApi(state: PreviewState, nextId: () => string) {
  const enrolled = new Map<string, ProfileKey>()

  function member(coderUserId: string): AdminUser {
    requireAdmin(state)
    const user = state.users.find((item) => item.subject.coder_user_id === coderUserId)
    if (!user) fail(404, 'NOT_FOUND', 'User not found.')
    return user
  }

  // Changes in usage and active grants must not invalidate an open editor.
  const versions = new Map<string, { fields: string; revision: string }>()
  function details(user: AdminUser): AdminUser {
    const { coder_user_id: id, username, tier, status, is_admin } = user.subject
    const fields = JSON.stringify([username, tier, status, is_admin, !!user.gpu_access_managed, user.limits])
    const previous = versions.get(id)
    const revision = previous?.fields === fields ? previous.revision : nextId()
    versions.set(id, { fields, revision })
    return clone({ ...user, settings_revision: revision, grants: grantsFor(state, id) })
  }

  function studentSetup(user: AdminUser): StudentSetup {
    const id = user.subject.coder_user_id
    if (user.subject.status === 'suspended') return { stage: 'blocked', reason: 'suspended' }
    const profile = enrolled.get(id)
    if (profile) return { stage: 'storage', profile }
    if (user.home.status !== 'NOT_CONFIGURED' || user.subject.tier !== 'basic' || user.subject.is_admin) {
      return { stage: 'blocked', reason: 'existing_setup' }
    }
    return { stage: 'available', options: clone(profiles) }
  }
  return {
    async getMeta(): Promise<Meta> {
      await sleep(80)
      return {
        service: 'lab-policy',
        contract_version: '1.3.3',
        policy_version: 'fixture-preview',
        build: { commit: 'fixture', built_at: at(-1) },
      }
    },

    async getMe(): Promise<Me> {
      await sleep()
      return clone({ ...state.me, grants: grantsFor(state, state.me.subject.coder_user_id) })
    },

    async getMyUsage(): Promise<UsageView> {
      await sleep()
      return clone(state.me.usage)
    },

    async getMyHome(): Promise<Home> {
      await sleep()
      return clone(state.me.home)
    },

    async listPools(): Promise<PoolList> {
      await sleep()
      return { items: clone(state.me.pools) as Pool[] }
    },

    async adminListUsers(params: UserListParams = {}): Promise<UserList> {
      await sleep()
      requireAdmin(state)
      const query = params.q?.trim().toLowerCase()
      const items = state.users
        .filter(
          (user) =>
            !query ||
            user.subject.username.toLowerCase().includes(query) ||
            (user.subject.display_name ?? '').toLowerCase().includes(query),
        )
        .filter((user) => !params.tier || user.subject.tier === params.tier)
        .filter((user) => !params.status || user.subject.status === params.status)
        .sort((a, b) => a.subject.username.localeCompare(b.subject.username))
      return { items: clone(items), next_cursor: null }
    },

    async adminGetUser(coderUserId: string): Promise<AdminUser> {
      await sleep()
      const user = member(coderUserId)
      return details(user)
    },

    async adminUpdateUser(coderUserId: string, body: UpdateUser, _idempotencyKey: string): Promise<AdminUser> {
      await sleep(260)
      const user = member(coderUserId)
      if (!body.expected_revision || body.expected_revision !== details(user).settings_revision) {
        fail(409, 'CONFLICT', 'Reload member settings.', {
          reason: body.expected_revision ? 'settings_changed' : 'settings_revision_required',
        })
      }
      if (body.tier) user.subject.tier = body.tier
      if (body.status) user.subject.status = body.status
      if (body.limits) user.limits = { ...user.limits, ...body.limits }
      state.audit.unshift({
        id: nextId(),
        action: body.limits ? 'user.budget.update' : body.status ? 'user.status.update' : 'user.tier.update',
        actor_id: state.me.subject.coder_user_id,
        subject_id: coderUserId,
        resource_type: 'user',
        decision: 'allow',
        reason: body.reason,
        occurred_at: new Date().toISOString(),
      })
      return details(user)
    },

    async adminGetHome(coderUserId: string): Promise<Home> {
      await sleep()
      const user = member(coderUserId)
      return clone(user.home)
    },

    async adminStudentSetup(id): Promise<StudentSetup> {
      await sleep()
      return studentSetup(member(id))
    },

    async adminEnrollStudent(id, username, key): Promise<StudentSetup> {
      await sleep()
      const user = member(id)
      const view = studentSetup(user)
      const profile = profiles.find((item) => item.key === key)
      if (!profile || view.stage !== 'available' || user.subject.username !== username) {
        fail(409, 'CONFLICT', 'Account changed.')
      }
      user.limits = {
        cpu_millicores: profile.cores * 1000,
        memory_bytes: profile.memory_gib * 2 ** 30,
        max_workspaces: profile.workspaces,
        home_bytes: profile.home_gib * 2 ** 30,
        gpu_standard: 0,
        gpu_premium: 0,
        scratch_bytes: 0,
      }
      user.home.status = 'PROVISIONING'
      enrolled.set(id, key)
      return { stage: 'storage', profile: key }
    },

    async adminProvisionHome(
      coderUserId: string,
      requestedBytes: number | null,
      _idempotencyKey: string,
    ): Promise<Home> {
      await sleep(240)
      const user = member(coderUserId)
      const bytes = requestedBytes ?? user.limits.home_bytes ?? null
      if (bytes === null) fail(400, 'VALIDATION_FAILED', 'No Home capacity is configured for this user.')
      user.home = {
        coder_user_id: coderUserId,
        status: 'PROVISIONING',
        quota: { configured: true, hard_limit_bytes: bytes, used_bytes: null, enforce: 'project_quota' },
        provision_task_id: nextId(),
        updated_at: new Date().toISOString(),
      }
      state.audit.unshift({
        id: nextId(),
        action: 'home.provision.request',
        actor_id: state.me.subject.coder_user_id,
        subject_id: coderUserId,
        resource_type: 'home',
        decision: 'info',
        occurred_at: new Date().toISOString(),
      })
      // Fixture-only simulation of the asynchronous storage task.
      setTimeout(() => {
        if (user.home.status === 'PROVISIONING') {
          user.home = {
            ...user.home,
            status: 'READY',
            last_error: undefined,
            updated_at: new Date().toISOString(),
          }
        }
      }, 1200)
      return clone(user.home)
    },

    async adminListAudit(params: AuditListParams = {}): Promise<AuditList> {
      await sleep()
      requireAdmin(state)
      const items = state.audit
        .filter((event) => !params.action?.length || params.action.includes(event.action))
        .filter((event) => !params.actor_id || event.actor_id === params.actor_id)
        .filter((event) => !params.subject_id || event.subject_id === params.subject_id)
        .sort((a, b) => Date.parse(b.occurred_at) - Date.parse(a.occurred_at))
      return { items: clone(items), next_cursor: null }
    },
  } satisfies Partial<PortalApi>
}
