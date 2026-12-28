import { workspaceBaseCards, workspaceGrantCards, workspacePermissions } from '../../lib/pool_access'
import {
  resourceSnapshot,
  workspaceConnections,
  workspaceList,
  type ResourceScenario,
} from '../resources-fixtures'
import type {
  ResourceSnapshot,
  WorkspaceConnections,
  WorkspaceList,
  WorkspaceListParams,
} from '../resources-types'
import { fail, sleep, grantsFor } from './shared'
import type { PortalApi } from '../client'
import type { PreviewState } from './shared'

export function workspaceApi(state: PreviewState, scenario: ResourceScenario) {
  let resourceCalls = 0
  let workspaceCalls = 0
  const ownerId = state.me.subject.coder_user_id

  return {
    async getResourceSnapshot(): Promise<ResourceSnapshot> {
      await sleep()
      resourceCalls += 1
      if ((scenario === 'failing' || scenario === 'expired-failing') && resourceCalls > 1) {
        fail(503, 'UNAVAILABLE', '演示：资源服务刷新失败。')
      }
      return resourceSnapshot(scenario)
    },

    async getGpuAuthorizations(): Promise<import('../gpu').GPUAuthorizationView> {
      await sleep()
      const pool = 'gpu-standard'
      const grants = grantsFor(state, ownerId)
      const me = { ...state.me, grants }
      const { active } = workspacePermissions(me, pool)
      const base = workspaceBaseCards(me, pool)
      const used = me.usage.usage.gpu_standard ?? 0
      const reserved = me.usage.reserved.gpu_standard ?? 0
      // This scenario has one standard pool with time-limited extra cards.
      // Its sample workspace consumes the permanent allowance first.
      const extra = Math.max(
        0,
        ...active.filter((g) => g.spec.gpu_scope === 'tier_extra').map(workspaceGrantCards),
      )
      const remaining = Math.max(0, base + extra - used - reserved)
      return {
        items: grants
          .filter((g) => g.spec.pool === pool && g.spec.gpu_scope !== 'training')
          .map((g) => {
            const allowed = workspaceGrantCards(g)
            return {
              grant_id: g.id,
              state: g.state,
              pool,
              valid_from: g.valid_from,
              valid_until: g.valid_until,
              allowed_cards: allowed,
              used_cards: 0,
              remaining_cards: g.state === 'ACTIVE' ? Math.min(remaining, allowed) : 0,
            }
          }),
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

    async listGPUTypes(): Promise<{
      items: import('../environments').GPUType[]
      tiers: Record<string, import('../environments').GPUTierAvailability>
    }> {
      await sleep()
      return {
        items: [
          {
            type_id: 'tesla-t4-16gb',
            vendor: 'NVIDIA',
            product_name: 'Tesla T4',
            memory_bytes: 16 * 1024 ** 3,
            visible_memory_bytes: 15 * 1024 ** 3,
            tier: 'standard',
            whole_card: true,
            schedulable: true,
            mixed_card_node: false,
            capacity_known: true,
            total: 4,
            available: 4,
            max_single_node: 1,
          },
        ],
        tiers: {
          standard: { registered_types: 1, capacity_known: true, total: 4, available: 4 },
          premium: { registered_types: 0, capacity_known: false, total: null, available: null },
        },
      }
    },

    async listMyWorkspaces(_params: WorkspaceListParams = {}): Promise<WorkspaceList> {
      await sleep()
      workspaceCalls += 1
      if (scenario === 'session' && workspaceCalls > 1) {
        fail(401, 'UNAUTHENTICATED', '演示：会话已过期。')
      }
      const result = workspaceList(Date.now(), scenario === 'stopped' && workspaceCalls > 1)
      return { ...result, items: result.items.map((item) => ({ ...item, owner_id: ownerId })) }
    },

    async getWorkspaceUsage(workspaceId: string): Promise<import('../runtime').WorkspaceRuntimeUsage> {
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
        cpu: {
          status: 'fresh',
          limit_vcpu: 2,
          usage_vcpu: first ? 0.8 : 0.2,
          usage_percent_of_limit: first ? 40 : 10,
        },
        memory: {
          status: 'fresh',
          limit_bytes: 4 * 1024 ** 3,
          used_bytes: first ? 2 * 1024 ** 3 : 512 * 1024 ** 2,
          usage_includes_cache: true,
        },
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
  } satisfies Partial<PortalApi>
}
