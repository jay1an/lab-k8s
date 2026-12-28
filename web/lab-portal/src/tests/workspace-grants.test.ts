import { describe, expect, it } from 'vitest'
import type { Me, Grant } from '../api/types'
import type { GPUAuthorizationView } from '../api/gpu'
import sample from '../fixtures/me/me-basic.json'
import { poolAccess } from '../lib/pool_access'
import { grantWindow } from '../lib/grantWindow'
import { gpuAllowance } from '../lib/workspace_capacity'
import { workspaceGrant } from './workspaceGrant'

const pool = 'gpu-standard'
function account(...grants: Grant[]): Me {
  const me = structuredClone(sample) as unknown as Me
  me.grants = grants
  return me
}

describe('本人工作区的 GPU 临时额度', () => {
  it('只认可有效时段内可用的授权，计划授权早于过期记录，生效授权优先', () => {
    const later = new Date(Date.now() + 60_000).toISOString()
    const scheduled = workspaceGrant({ state: 'SCHEDULED', valid_from: later })
    const expired = workspaceGrant({ state: 'SCHEDULED', valid_until: new Date().toISOString() })
    expect(poolAccess(account(expired), pool).kind).toBe('expired')
    expect(poolAccess(account(expired, scheduled), pool).kind).toBe('planned')
    expect(poolAccess(account(expired, scheduled, workspaceGrant()), pool).kind).toBe('grant')
    expect(poolAccess(account(workspaceGrant({ state: 'REVOKED', valid_from: later })), pool).kind).toBe('none')
  })

  it('按服务端时间区间包含起始瞬间，结束瞬间立即失效', () => {
    const g = workspaceGrant()
    const from = Date.parse(g.valid_from)
    expect(grantWindow(g, g.subject_id, from - 1)).toBe('planned')
    expect(grantWindow(g, g.subject_id, from)).toBe('active')
    expect(grantWindow(g, g.subject_id, Date.parse(g.valid_until))).toBe('expired')
    expect(grantWindow({ ...g, state: 'SCHEDULED' }, g.subject_id, from)).toBe('planned')
  })

  it('新建时提示原工作区，另有通用授权时仍可新建', () => {
    const grant = workspaceGrant({ workspace_id: 'original' })
    const me = account(grant)
    expect(poolAccess(me, pool)).toEqual({ allowed: false, kind: 'bound' })
    expect(gpuAllowance(me, pool, null).remainingCards).toBe(0)
    expect(gpuAllowance(me, pool, null, 'original').remainingCards).toBe(1)
    me.grants.push(workspaceGrant({ id: 'other' }))
    expect(poolAccess(me, pool).kind).toBe('grant')
  })

  it.each([
    { subject_id: 'another' },
    { revoked_at: new Date().toISOString() },
    { uses_consumed: 1 },
    { valid_from: 'invalid' },
    { valid_until: 'invalid' },
    { state: 'EXHAUSTED' as const },
  ])('不可用于新工作区的授权 %o', (change) => {
    const me = account(workspaceGrant(change))
    expect(poolAccess(me, pool)).toEqual({ allowed: false, kind: 'none' })
    expect(gpuAllowance(me, pool, null).remainingCards).toBe(0)
  })

  it('旧接口不能从无关授权获得张数，也不能把零张当成一张', () => {
    const grant = workspaceGrant()
    const me = account(grant)
    const item = {
      grant_id: grant.id,
      pool,
      state: 'ACTIVE',
      valid_from: grant.valid_from,
      valid_until: grant.valid_until,
      allowed_cards: 1,
      used_cards: 1,
      remaining_cards: 0,
    }
    const legacy: GPUAuthorizationView = {
      account_limit_cards: 3,
      account_remaining_cards: 3,
      account_used_cards: 0,
      items: [{ ...item, grant_id: 'another', remaining_cards: 3 }, item],
    }
    expect(gpuAllowance(me, pool, legacy).remainingCards).toBe(0)
    item.remaining_cards = 1
    expect(gpuAllowance(me, pool, legacy).remainingCards).toBe(1)
    grant.spec.max_spec.gpu_standard = 0
    expect(gpuAllowance(me, pool, null).remainingCards).toBe(0)
  })

  it('基础额度独立可用，授权快照跨越撤销时不能多出一张', () => {
    const grant = workspaceGrant()
    const me = account(grant)
    me.usage.limits.gpu_standard = 1
    const item = {
      grant_id: grant.id,
      pool,
      state: 'ACTIVE',
      valid_from: grant.valid_from,
      valid_until: grant.valid_until,
      allowed_cards: 1,
      used_cards: 0,
      remaining_cards: 1,
    }
    const auth: GPUAuthorizationView = {
      items: [item],
      account_limit_cards: 1,
      account_remaining_cards: 1,
      account_used_cards: 0,
      pools: {
        [pool]: {
          pool,
          base_cards: 1,
          extra_cards: 1,
          effective_limit_cards: 2,
          remaining_cards: 2,
          account_limit_cards: 1,
          account_used_cards: 0,
          account_reserved_cards: 0,
          direct_eligible: true,
          request_max_cards: 2,
        },
      },
    }
    expect(gpuAllowance(me, pool, auth).remainingCards).toBe(2)
    item.state = 'REVOKED'
    expect(gpuAllowance(me, pool, auth).remainingCards).toBe(1)
    item.state = 'ACTIVE'
    grant.state = 'REVOKED'
    expect(gpuAllowance(me, pool, auth).remainingCards).toBe(1)
    me.usage.limits.gpu_standard = 0
    expect(gpuAllowance(me, pool, auth).remainingCards).toBe(0)
    me.usage.limits.gpu_standard = 1
    auth.pools![pool].account_reserved_cards = 1
    expect(gpuAllowance(me, pool, auth).remainingCards).toBe(0)
  })
})
