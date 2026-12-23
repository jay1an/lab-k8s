import { usePortal } from '../portal/PortalProvider'
import { useAsync } from './useAsync'

/** A workspace mount is independent of both Cloud role membership and the Home volume. */
export function useStorageAccess() {
  const { api, me } = usePortal()
  const owner = me?.subject.coder_user_id
  const query = useAsync(async () => {
    if (!owner || !api.getStorageAccess) return null
    const access = await api.getStorageAccess()
    if (!Number.isSafeInteger(access.exchange_bytes) || access.exchange_bytes < 0 ||
        typeof access.datasets !== 'boolean' || typeof access.models !== 'boolean') {
      throw new Error('挂载信息不完整')
    }
    return { access, owner }
  }, [api, me], owner)
  return {
    access: !query.error && query.data?.owner === owner ? query.data?.access : undefined,
    loading: query.loading,
    error: query.error,
    retry: query.reload,
  }
}
