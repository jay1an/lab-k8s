import { useAsync } from './useAsync'
import type { Me } from '../api/types'
import type { WorkspacePool } from '../lib/workspace_catalog'
import { usePortal } from '../portal/PortalProvider'
import { workspaceBaseCards } from '../lib/pool_access'

/**
 * An extra grant raises concurrent capacity. A busy card can be requested
 * for later. Never use the current free count or the largest idle node.
 *
 * Members with a separate training allowance can only spend these extra
 * cards in workspaces. For them, also consider published template limits
 * and the number of workspaces. Older shared grants can span jobs as well.
 */
export function useExtraCapacity(me: Me, pool: WorkspacePool | null) {
  const { api } = usePortal()
  const independent = !!me.training_allowance
  const slots = me.usage.limits.max_workspaces
  const base = pool ? workspaceBaseCards(me, pool) : 0
  const state = useAsync(async () => {
    if (!pool || pool === 'cpu') return null
    const [inventory, catalog] = await Promise.all([
      api.listGPUTypes?.(),
      independent && slots != null ? api.listWorkspaceImages?.() : undefined,
    ])
    const tier = inventory?.tiers?.[pool === 'gpu-standard' ? 'standard' : 'premium']
    const total = tier?.total
    const known = tier?.capacity_known && total != null && Number.isSafeInteger(total) && total >= 0
    const template = catalog?.items.reduce((max, image) =>
      image.pool === pool && image.max_gpu_cards > max ? image.max_gpu_cards : max, 0)
    const places = slots != null && slots >= 0 && template ? slots * template : null
    const ceiling = Math.min(known ? total : Infinity, places ?? Infinity)
    return Number.isFinite(ceiling) ? Math.min(16, Math.max(ceiling - base, 0)) : null
  }, [api, independent, slots, base, pool], me.subject.coder_user_id + '/' + pool, { clearOnError: true })
  return state
}
