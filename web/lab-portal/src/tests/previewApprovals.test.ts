import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createFixtureApi } from '../api/fixtures'
import type { ApproveRequest } from '../api/types'

const epoch = Date.parse('2029-01-02T00:00:00Z')
const after = (hours: number) => new Date(epoch + hours * 3600000).toISOString()
const decision: ApproveRequest = {
  valid_from: after(0),
  valid_until: after(24),
  gpu_count: 1,
  reason: '批准部分申请',
}

async function ready<T>(promise: Promise<T>): Promise<T> {
  // Observe a rejected synthetic reply before advancing its timer.
  const observed = promise.then(
    (value) => () => value,
    (reason: unknown) => () => {
      throw reason
    },
  )
  await vi.advanceTimersByTimeAsync(1000)
  return (await observed)()
}

async function queue() {
  const api = createFixtureApi('admin')
  const { items } = await ready(api.adminListRequests())
  const member = items.find((request) => request.gpu_scope === 'tier_extra')!
  const self = items.find((request) => request.pool === 'cpu')!
  const training = items.find((request) => request.gpu_scope === 'training')!
  return { api, member, self, training }
}

describe('preview account boundaries', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(epoch)
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('keeps an isolated revision per member and rejects stale quota edits', async () => {
    const { api, member } = await queue()
    const id = member.subject_id
    const a = await ready(api.adminGetUser(id))
    const b = await ready(api.adminGetUser(id))
    expect(a.settings_revision).toBeTruthy()
    expect(a.settings_revision).toBe(b.settings_revision)
    const changed = await ready(
      api.adminUpdateUser(
        id,
        {
          expected_revision: a.settings_revision!,
          reason: 'new CPU quota',
          limits: { cpu_millicores: 10500 },
        },
        'edit-1',
      ),
    )
    expect(changed.settings_revision).not.toBe(a.settings_revision)
    expect(changed.limits).toEqual({ ...a.limits, cpu_millicores: 10500 })
    await expect(
      ready(
        api.adminUpdateUser(
          id,
          {
            expected_revision: b.settings_revision!,
            reason: 'stale tab',
            limits: { memory_bytes: 0 },
          },
          'edit-2',
        ),
      ),
    ).rejects.toMatchObject({ status: 409, details: { reason: 'settings_changed' } })
    expect(await ready(api.adminGetUser(id))).toEqual(changed)
  })

  it('rejects self approval even when called outside the dialog', async () => {
    const { api, self } = await queue()
    await expect(ready(api.approveRequest(self.id, decision, 'approve-own'))).rejects.toMatchObject({
      status: 403,
      code: 'ACCESS_DENIED',
      details: { reason: 'self_approval' },
    })
    expect((await ready(api.getRequest(self.id))).status).toBe('PENDING')
  })

  it('preserves the request while narrowing the grant to the approved count and duration', async () => {
    const { api, member } = await queue()
    const result = await ready(api.approveRequest(member.id, decision, 'approve-one'))
    expect(result.request.spec.gpu_standard).toBe(2)
    expect(result.grant.spec.max_spec.gpu_standard).toBe(1)
    expect(result.grant.spec.gpu_scope).toBe('tier_extra')
    expect(result.grant.spec.gpu_tier).toBe('standard')
    expect(Date.parse(result.grant.valid_until)).toBe(epoch + member.duration_seconds * 1000)
  })

  it('rejects an approval above the request before changing the pending record', async () => {
    const { api, member } = await queue()
    await expect(
      ready(api.approveRequest(member.id, { ...decision, gpu_count: 3 }, 'too-many')),
    ).rejects.toMatchObject({ status: 400 })
    expect((await ready(api.getRequest(member.id))).status).toBe('PENDING')
  })

  it('keeps other students out of the personal grant list and respects admin filters', async () => {
    const { api, member, self } = await queue()
    const result = await ready(api.approveRequest(member.id, decision, 'approve-one'))
    expect((await ready(api.listMyGrants())).items).toEqual([])
    expect((await ready(api.getMe())).grants).toEqual([])
    expect((await ready(api.adminListGrants({ subject_id: self.subject_id }))).items).toEqual([])
    expect((await ready(api.adminListGrants({ subject_id: member.subject_id }))).items).toEqual([result.grant])
    expect((await ready(api.adminGetUser(member.subject_id))).grants).toEqual([result.grant])
  })

  it('recomputes grant windows by the scenario clock', async () => {
    const { api, member } = await queue()
    const planned = { ...decision, valid_from: after(1), valid_until: after(3) }
    const { grant } = await ready(api.approveRequest(member.id, planned, 'next-hour'))
    expect(grant.state).toBe('SCHEDULED')
    vi.setSystemTime(Date.parse(planned.valid_from))
    const active = await ready(api.adminListGrants({ state: ['ACTIVE'] }))
    expect(active.items.map((g) => g.id)).toEqual([grant.id])
    vi.setSystemTime(Date.parse(planned.valid_until))
    expect((await ready(api.adminGetUser(member.subject_id))).grants?.[0].state).toBe('EXPIRED')
  })

  it('creates sample data relative to this preview session and retains inactive cards in the history only', async () => {
    const api = createFixtureApi('basic')
    const me = await ready(api.getMe())
    const active = me.grants.find((grant) => grant.state === 'ACTIVE')!
    expect(Date.parse(active.valid_until)).toBeGreaterThan(epoch)
    const summary = await ready(api.getGpuAuthorizations!())
    expect(summary.items.map((item) => item.grant_id)).toEqual(me.grants.map((grant) => grant.id))
    expect(summary.items.find((item) => item.state === 'EXPIRED')?.remaining_cards).toBe(0)
    vi.setSystemTime(Date.parse(active.valid_until))
    expect((await ready(api.getGpuAuthorizations!())).pools?.['gpu-standard'].extra_cards).toBe(0)
  })

  it('separates the one-time training budget from its dispatch window', async () => {
    const { api, training } = await queue()
    await expect(ready(api.approveRequest(training.id, decision, 'missing-runtime'))).rejects.toMatchObject({
      status: 400,
    })
    const result = await ready(
      api.approveRequest(training.id, { ...decision, run_seconds: 3600 }, 'approve-training'),
    )
    expect(result.grant).toMatchObject({
      spec: { gpu_scope: 'training', max_spec: { gpu_standard: 1 }, max_uses: 1 },
      run_seconds: 3600,
      valid_until: after(24),
    })
    expect((await ready(api.listMyGrants())).items).toEqual([])
  })

  it('keeps preview image IDs canonical and administrator actions restricted', async () => {
    const api = createFixtureApi('basic')
    const list = await ready(api.listMyPersonalImages!())
    expect(list.items.length).toBeGreaterThan(0)
    for (const image of list.items) expect(image.id).toMatch(/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/)
    await expect(ready(api.adminListPersonalImages!())).rejects.toMatchObject({ status: 403 })
    await expect(
      ready(
        api.adminPersonalImageAction!(
          list.items[0].id,
          'revoke',
          { digest: list.items[0].digest ?? '', reason: 'test' },
          'revoke',
        ),
      ),
    ).rejects.toMatchObject({ status: 403 })
    expect((await ready(api.listMyPersonalImages!())).items).toEqual(list.items)
  })

  it('keeps rejected and repeated revocations out of the audit log', async () => {
    const { api, member } = await queue()
    const { grant } = await ready(api.approveRequest(member.id, decision, 'approve'))
    await expect(ready(api.revokeGrant(grant.id, 'test', 'invalid', 'other-job'))).rejects.toMatchObject({
      status: 409,
    })
    const first = await ready(api.revokeGrant(grant.id, 'test', 'first'))
    const second = await ready(api.revokeGrant(grant.id, 'test', 'second'))
    expect(first.state).toBe('REVOKED')
    expect(second).toEqual(first)
    const audit = await ready(api.adminListAudit({ action: ['grant.revoke'] }))
    expect(audit.items.filter((event) => event.resource_id === grant.id)).toHaveLength(1)
  })
})
