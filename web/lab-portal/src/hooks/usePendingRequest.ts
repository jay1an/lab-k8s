import type { WorkspacePool } from '../lib/workspace_catalog'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from './useAsync'

/** A pending request is unique per member and pool, independent of card count. */
export function usePendingRequest(pool: WorkspacePool) {
  const { api, me } = usePortal()
  const owner = me?.subject.coder_user_id
  return useAsync(async () => {
    if (!owner || !api.listMyRequests) return null
    const result = await api.listMyRequests({ pool, status: ['PENDING'], limit: 12 })
    return result.items.find(row =>
      row.subject_id === owner && row.pool === pool && row.status === 'PENDING') ?? null
  }, [api, owner, pool], owner + '/' + pool)
}
