import { describe, expect, it } from 'vitest'
import { ApiError } from '../api/client'
import { createFixtureApi } from '../api/fixtures'
import { workspaceList } from '../api/resources-fixtures'

describe('fixture adapter', () => {
  it('uses the scenario clock for all observations and for the temporary GPU lease', () => {
    const now = Date.parse('2028-02-29T23:40:00Z')
    const { items } = workspaceList(now)
    for (const row of items) expect(Date.parse(row.observed_at!)).toBe(now - 25_000)
    expect(items[0].extra_state).toBe('active')
    expect(Date.parse(items[0].extra_valid_until!)).toBe(now + 3_600_000)
    expect(workspaceList(now, true).items[0].extra_state).toBe('released')
  })

  it('models the three member tiers plus an independent admin', async () => {
    const basic = await createFixtureApi('basic').getMe()
    expect(basic.subject.tier).toBe('basic')
    expect(basic.subject.is_admin).toBe(false)

    const advanced = await createFixtureApi('advanced').getMe()
    expect(advanced.subject.tier).toBe('advanced')
    expect(advanced.subject.is_admin).toBe(false)

    const admin = await createFixtureApi('admin').getMe()
    expect(admin.subject.is_admin).toBe(true)
    expect(admin.subject.tier).toBe('basic')
  })

  it('keeps Premium closed and never reports it as available', async () => {
    const me = await createFixtureApi('basic').getMe()
    const premium = me.pools.find((pool) => pool.id === 'gpu-premium')
    expect(premium?.open).toBe(false)
    expect(premium?.closed_reason).toMatch(/premium/i)
  })

  it('separates an unconfigured Home from a zero quota', async () => {
    const me = await createFixtureApi('onboarding').getMe()
    expect(me.home.status).toBe('NOT_CONFIGURED')
    expect(me.home.quota.configured).toBe(false)
    expect(me.home.quota.hard_limit_bytes).toBeNull()
  })

  it('replays the original key and returns the pending request on a different key', async () => {
    const api = createFixtureApi('basic')
    const me = await api.getMe()
    const pool = me.pools.find((item) => item.id === 'gpu-standard')!
    const [original] = (await api.listMyRequests({pool:pool.id, status:['PENDING']})).items
    const workspace = { pool: pool.id, gpu_tier:'standard', gpu_scope:'tier_extra', gpu_count:2,
      duration_seconds: 3600, reason: 'benchmark' } as const
    await expect(api.createRequest(workspace, 'workspace-key')).rejects.toMatchObject({status:409, body: original})
    const body = {...workspace, gpu_scope:'training'} as const
    const first = await api.createRequest(body, 'idem-key-0001')
    expect(await api.createRequest(body, 'idem-key-0001')).toEqual(first)
    await expect(api.createRequest({...body, reason:'changed'}, 'idem-key-0001')).rejects.toMatchObject({
      status:409, code:'IDEMPOTENCY_MISMATCH',
    })
    await expect(api.createRequest(body, 'idem-key-0002')).rejects.toMatchObject({ status:409, body:first })
    const list = await api.listMyRequests()
    const matching = list.items.filter(
      (item) =>
        item.status === 'PENDING' &&
        item.pool === 'gpu-standard' &&
        item.spec.gpu_standard === 2 &&
        item.gpu_scope === 'training',
    )
    expect(matching).toHaveLength(1)
  })

  it('refuses admin endpoints for a non-admin tier, including All-Pool Member', async () => {
    const api = createFixtureApi('advanced')
    const error = (await api.adminListUsers().catch((reason: unknown) => reason)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(403)
    expect(error.code).toBe('ACCESS_DENIED')
  })

  it('only cancels pending requests', async () => {
    const api = createFixtureApi('basic')
    const list = await api.listMyRequests()
    const approved = list.items.find((item) => item.status === 'APPROVED')!
    const error = (await api.cancelRequest(approved.id, '', 'idem-key-0003').catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(409)
  })
})
