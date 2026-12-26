import { requestUse, type RequestUse } from '../lib/applications'
import type { WorkspacePool } from '../lib/workspace_catalog'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from './useAsync'

/** A pending request is unique per member, pool and use, independent of card count. */
export function usePendingRequest(pool: WorkspacePool | null, use: RequestUse = 'workspace') {
  const { api, me } = usePortal()
  const owner = me?.subject.coder_user_id
  // A completed empty lookup and the absence of a successful lookup have
  // different actions. Keep the former through background refreshes only.
  const { data, ...state } = useAsync(
    async () => {
      if (!owner || !pool || !api.listMyRequests) return { pending: null }
      const result = await api.listMyRequests({ pool, status: ['PENDING'], limit: 12 })
      const pending =
        result.items.find(
          (row) =>
            row.subject_id === owner &&
            row.pool === pool &&
            row.status === 'PENDING' &&
            requestUse(row) === use,
        ) ?? null
      return { pending }
    },
    [api, owner, pool, use],
    [owner, pool, use].join('/'),
    { clearOnError: true },
  )
  return { ...state, data: data?.pending ?? null, checking: state.loading && data === null }
}
