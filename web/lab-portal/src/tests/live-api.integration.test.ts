// @vitest-environment node
//
// Real public-API round trip for the frozen v1.1 contract. It is skipped unless
// the coordinator (or a developer) points it at a running Lab API:
//
//   LAB_PORTAL_LIVE_BASE=http://127.0.0.1:18099/api/v2/lab/platform \
//   LAB_PORTAL_LIVE_MEMBER_TOKEN=member-token \
//   LAB_PORTAL_LIVE_ADMIN_TOKEN=admin-token \
//   npx vitest run src/tests/live-api.integration.test.ts
//
// The browser normally sends the official Coder cookie; Node's fetch does not
// manage cookies, so a thin wrapper injects the same cookie header. The
// adapter under test is the real LiveApi, not a mock.
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { LiveApi } from '../api/client'
import type { ApiError } from '../api/client'
import type { AccessRequest } from '../api/types'

const base = process.env.LAB_PORTAL_LIVE_BASE ?? ''
const memberToken = process.env.LAB_PORTAL_LIVE_MEMBER_TOKEN ?? ''
const adminToken = process.env.LAB_PORTAL_LIVE_ADMIN_TOKEN ?? ''
const advancedToken = process.env.LAB_PORTAL_LIVE_ADVANCED_TOKEN ?? ''
const enabled = Boolean(base && memberToken && adminToken && advancedToken)

// Use the same tier selection as the student form. Whole-card requests
// without a tier or a GPU type are rejected before reaching approval.
const standardGPU = { gpu_tier: 'standard', gpu_scope: 'tier_extra', gpu_count: 1 } as const
const session = { token: memberToken }
let realFetch: typeof fetch
let memberApi: LiveApi
let adminApi: LiveApi
let created: AccessRequest
let grantId: string

function installCookieFetch(): void {
  realFetch = globalThis.fetch
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const headers = new Headers(init?.headers)
    if (session.token) headers.set('Cookie', `coder_session_token=${session.token}`)
    // Browsers add Origin to same-origin writes; Node fetch does not.
    if (init?.method && !['GET', 'HEAD'].includes(init.method.toUpperCase())) {
      headers.set('Origin', new URL(base).origin)
    }
    return realFetch(input, { ...init, headers })
  }) as typeof fetch
}

describe.skipIf(!enabled)('live Lab API round trip (v1.1)', () => {
  beforeAll(async () => {
    installCookieFetch()
    memberApi = new LiveApi(base)
    adminApi = new LiveApi(base)
    session.token = memberToken
    const me = await memberApi.getMe()
    expect(me.subject.is_admin).toBe(false)
    memberApi.setCsrfToken(me.csrf_token)
  })

  afterAll(() => {
    if (realFetch) globalThis.fetch = realFetch
  })

  it('reads the member session, quota, Home and pools from the real service', async () => {
    session.token = memberToken
    const me = await memberApi.getMe()
    expect(me.usage.limits).toBeDefined()
    expect(me.csrf_token.length).toBeGreaterThan(10)
    expect(me.pools.map((pool) => pool.id)).toEqual(expect.arrayContaining(['cpu', 'gpu-standard', 'gpu-premium']))
    expect(me.home.coder_user_id).toBe(me.subject.coder_user_id)
    const usage = await memberApi.getMyUsage()
    expect(usage.limits).toBeDefined()
  })

  it('rejects an invalid session instead of returning synthetic data', async () => {
    session.token = 'invalid-session-token'
    const anonymous = new LiveApi(base)
    const error = (await anonymous.getMe().catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(401)
    expect(error.code).toBe('UNAUTHENTICATED')
    session.token = memberToken
  })

  it('submits a GPU request and does not duplicate it on resubmission', async () => {
    session.token = memberToken
    const body = {
      pool: 'gpu-standard' as const,
      ...standardGPU,
      spec: { cpu_millicores: 2000, memory_bytes: 4 * 1024 ** 3, gpu_standard: 1, gpu_premium: 0 },
      duration_seconds: 3600,
      reason: 'W4 round-four public API round trip',
    }
    created = await memberApi.createRequest(body, `w4-r4-${Date.now()}`)
    expect(created.status).toBe('PENDING')
    expect(created.subject_id).toBe((await memberApi.getMe()).subject.coder_user_id)

    const replay = await memberApi.createRequest(body, `w4-r4-again-${Date.now()}`).catch((error: unknown) => error) as ApiError
    expect(replay.status).toBe(409)
    expect((replay.body as AccessRequest).id).toBe(created.id)

    const list = await memberApi.listMyRequests({ status: ['PENDING'] })
    expect(list.items.filter((item) => item.id === created.id)).toHaveLength(1)
  })

  it('lets an independent admin see and approve the request', async () => {
    session.token = adminToken
    adminApi.setCsrfToken((await adminApi.getMe()).csrf_token)
    const me = await adminApi.getMe()
    expect(me.subject.is_admin).toBe(true)

    const queue = await adminApi.adminListRequests({ status: ['PENDING'], limit: 50 })
    expect(queue.items.some((item) => item.id === created.id)).toBe(true)

    const now = Date.now()
    const result = await adminApi.approveRequest(
      created.id,
      {
        valid_from: new Date(now - 60_000).toISOString(),
        valid_until: new Date(now + 2 * 3600_000).toISOString(),
        reason: 'Approved by the W4 live adapter test',
      },
      `w4-r4-approve-${now}`,
    )
    expect(result.request.status).toBe('APPROVED')
    expect(result.grant.spec.pool).toBe('gpu-standard')
    grantId = result.grant.id
  })

  it('shows the decision and the issued grant to the member', async () => {
    session.token = memberToken
    const detail = await memberApi.getRequest(created.id)
    expect(detail.status).toBe('APPROVED')
    expect(detail.grant_id).toBe(grantId)
    expect(detail.decision?.reason).toContain('W4 live adapter test')

    const grants = await memberApi.listMyGrants({ state: ['ACTIVE', 'SCHEDULED'] })
    expect(grants.items.some((grant) => grant.id === grantId)).toBe(true)
  })

  it('refuses to withdraw an approved request', async () => {
    session.token = memberToken
    const error = (await memberApi.cancelRequest(created.id, 'too late', `w4-r4-cancel-${Date.now()}`).catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(409)
    expect(error.code).toBe('CONFLICT')
  })

  it('revokes the grant without claiming a forced stop', async () => {
    session.token = adminToken
    const revoked = await adminApi.revokeGrant(grantId, 'W4 live test cleanup', `w4-r4-revoke-${Date.now()}`)
    expect(revoked.state).toBe('REVOKED')
    expect(revoked.revoke_reason).toContain('W4 live test cleanup')
    expect(revoked).not.toHaveProperty('stopped_workspaces')
  })

  it('round trips an immutable resource template and refuses stale assignment choices', async () => {
    session.token = adminToken
    adminApi.setCsrfToken((await adminApi.getMe()).csrf_token)
    const id = crypto.randomUUID()
    const spec = {name:'隔离试验 '+id.slice(0,8),cores:4,memory_gib:12,workspaces:2,home_gib:30,
      monthly_credits:40,training:'approval' as const,gpus:0}
    const client = adminApi.resourceTemplates
    const created = await client.save({id,revision:0}, spec, crypto.randomUUID())
    const updated = await client.save(created, {...spec,monthly_credits:12}, crypto.randomUUID())
    expect(updated.revision).toBe(2)
    await expect(client.archive(created, crypto.randomUUID())).rejects.toMatchObject({status:409})
    expect(await client.list()).toContainEqual(updated)
    await client.archive(updated, crypto.randomUUID())
    expect((await client.list()).some(t => t.id === id)).toBe(false)
    session.token = memberToken
    await expect(memberApi.resourceTemplates.list()).rejects.toMatchObject({status:403})
  })

  it('keeps admin privileges independent of simulated GPU credits', async () => {
    const advancedId = '33333333-3333-4333-8333-333333333333'
    const advancedApi = new LiveApi(base)

    session.token = advancedToken
    const before = await advancedApi.getMe()
    expect(before.subject.is_admin).toBe(false)

    session.token = adminToken
    adminApi.setCsrfToken((await adminApi.getMe()).csrf_token)
    const detail = await adminApi.adminGetUser(advancedId)
    expect(detail.settings_revision).toBeTruthy()
    const updated = await adminApi.adminUpdateUser(
      advancedId,
      { expected_revision: detail.settings_revision!, monthly_credits: 30, reason: 'simulated allowance' },
      `admin-monthly-${Date.now()}`,
    )
    expect(updated.monthly_credits).toBe(30)
    const statement = await adminApi.gpuCredits.read(advancedId)
    expect(statement.monthly_credits).toBe(30)
    expect(statement.simulated).toBe(true)
    const overview = await adminApi.gpuCredits.overview(statement.period)
    expect(overview.items.filter((item) => item.coder_user_id === advancedId)).toMatchObject([{
      monthly_credits: 30,
      used_point_seconds: statement.used_point_seconds,
      available_point_seconds: statement.available_point_seconds,
      entry_count: statement.entry_count,
    }])
    expect((await adminApi.gpuCredits.activity()).queue).toBeInstanceOf(Array)
    for (const grain of ['hour', 'day', 'week', 'month'] as const) {
      const history = await adminApi.gpuCredits.history({ grain })
      expect(history.grain).toBe(grain)
      expect(history.users).toEqual([])
      expect(history.selection.utilization_percent).toBeNull()
    }

    session.token = advancedToken
    const after = await advancedApi.getMe()
    expect(after.usage.limits).toEqual(before.usage.limits)
    expect((await advancedApi.gpuCredits.read()).monthly_credits).toBe(30)
    expect(after.subject.is_admin).toBe(false)
    await expect(advancedApi.gpuCredits.overview()).rejects.toMatchObject({ status: 403 })
    await expect(advancedApi.gpuCredits.activity()).rejects.toMatchObject({ status: 403 })
    await expect(advancedApi.gpuCredits.history({ grain: 'week' })).rejects.toMatchObject({ status: 403 })

    const error = (await advancedApi.adminListUsers().catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(403)
    expect(error.code).toBe('ACCESS_DENIED')
    await expect(advancedApi.gpuCredits.read(advancedId)).rejects.toMatchObject({status:403})
    session.token = adminToken
    const restored = await adminApi.adminUpdateUser(
      advancedId,
      { expected_revision: updated.settings_revision!, monthly_credits: detail.monthly_credits!, reason: 'restore test baseline' },
      `restore-monthly-${Date.now()}`,
    )
    expect(restored.monthly_credits).toBe(detail.monthly_credits)
  })

  it('blocks self-approval on the server', async () => {
    session.token = adminToken
    const own = await adminApi.createRequest(
      {
        pool: 'gpu-standard',
        ...standardGPU,
        spec: { cpu_millicores: 1000, memory_bytes: 2 * 1024 ** 3, gpu_standard: 1, gpu_premium: 0 },
        duration_seconds: 600,
        reason: 'W4 self-approval probe',
      },
      `w4-r4-self-${Date.now()}`,
    )
    const now = Date.now()
    const error = (await adminApi
      .approveRequest(
        own.id,
        {
          valid_from: new Date(now - 60_000).toISOString(),
          valid_until: new Date(now + 3600_000).toISOString(),
          reason: 'self approval should fail',
        },
        `w4-r4-self-approve-${now}`,
      )
      .catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(403)
    expect(error.code).toBe('ACCESS_DENIED')
    expect(JSON.stringify(error.details ?? {})).toContain('self_approval')
  })
})
