import { createContext, useContext, useEffect } from 'react'
import type { ReactNode } from 'react'
import { usePortal } from './PortalProvider'
import { useAsync } from '../hooks/useAsync'
import { awaitingFirstHome } from '../lib/pool_access'

/** A workspace mount is independent of both Cloud role membership and the Home volume. */
function useCurrentAccess() {
  const { api, me } = usePortal()
  const owner = me?.subject.status === 'active' && !awaitingFirstHome(me) ? me.subject.coder_user_id : undefined
  const query = useAsync(async () => {
    if (!owner || !api.getStorageAccess) return null
    const access = await api.getStorageAccess()
    if (!Number.isSafeInteger(access.exchange_bytes) || access.exchange_bytes < 0 ||
        typeof access.datasets !== 'boolean' || typeof access.models !== 'boolean' ||
        (access.projects !== undefined && typeof access.projects !== 'boolean') ||
        (access.cloud_exchange !== undefined && typeof access.cloud_exchange !== 'boolean') ||
        (access.cloud_exchange === true && access.exchange_bytes === 0)) {
      throw new Error('挂载信息不完整')
    }
    return { access, owner }
  }, [api, me], owner, { clearOnError: true })
  useEffect(() => {
    if (!owner || !api.getStorageAccess) return
    const visible = () => {
      if (document.visibilityState === 'visible') query.reload()
    }
    document.addEventListener('visibilitychange', visible)
    return () => document.removeEventListener('visibilitychange', visible)
  }, [owner, api, query.reload])
  return {
    access: owner && !query.error && query.data?.owner === owner ? query.data.access : undefined,
    loading: query.loading,
    error: query.error,
    retry: query.reload,
  }
}

// The menu, overview, storage and training form must agree on revocation.
// Fetch once for the current account instead of issuing a request per link.
const Access = createContext<ReturnType<typeof useCurrentAccess> | null>(null)

export function StorageAccess({ children }: { children: ReactNode }) {
  const current = useCurrentAccess()
  return <Access.Provider value={current}>{children}</Access.Provider>
}

export function useStorageAccess() {
  const current = useContext(Access)
  if (!current) throw Error('StorageAccess provider missing')
  return current
}
