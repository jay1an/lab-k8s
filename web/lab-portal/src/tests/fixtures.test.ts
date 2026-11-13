import { describe, expect, it } from 'vitest'
import { ApiError } from '../api/client'
import { createFixtureApi } from '../api/fixtures'

describe('fixture adapter', () => {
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

  it('replays an equivalent pending request instead of duplicating it', async () => {
    const api = createFixtureApi('basic')
    const me = await api.getMe()
    const pool = me.pools.find((item) => item.id === 'gpu-standard')!
    const spec = { cpu_millicores: 2000, memory_bytes: 8 * 1024 ** 3, gpu_standard: 2, gpu_premium: 0 }
    const body = { pool: pool.id, spec, duration_seconds: 3600, reason: 'benchmark' }
    const first = await api.createRequest(body, 'idem-key-0001')
    const second = await api.createRequest(body, 'idem-key-0002')
    expect(second.id).toBe(first.id)
    const list = await api.listMyRequests()
    const matching = list.items.filter(
      (item) =>
        item.status === 'PENDING' &&
        item.pool === 'gpu-standard' &&
        item.spec.gpu_standard === 2 &&
        item.spec.cpu_millicores === 2000,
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
