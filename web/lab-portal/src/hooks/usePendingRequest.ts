import { requestUse, type RequestUse } from '../lib/applications'
import type { WorkspacePool } from '../lib/workspace_catalog'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from './useAsync'

/** A pending request is unique per member, pool and use, independent of card count. */
export function usePendingRequest(pool: WorkspacePool | null, use: RequestUse = 'workspace') {
  const { api, me } = usePortal()
  const owner = me?.subject.coder_user_id
  return useAsync(async () => {
    if (!owner || !pool || !api.listMyRequests) return null
    const result = await api.listMyRequests({ pool, status: ['PENDING'], limit: 12 })
    return result.items.find(row =>
      row.subject_id === owner && row.pool === pool && row.status === 'PENDING' && requestUse(row) === use) ?? null
  }, [api, owner, pool, use], [owner, pool, use].join('/'), { clearOnError: true })
}
