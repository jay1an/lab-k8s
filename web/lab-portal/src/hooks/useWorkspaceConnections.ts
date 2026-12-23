import { useEffect, useRef, useState } from 'react'
import type { WorkspaceSummary } from '../api/resources-types'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from './useAsync'

const lifetime = 60_000

// Both entry points must drop links when the current owner, workspace or connection changes.
// The caller keys its subtree by build ID, including when switching to a different template.
export function useWorkspaceConnections(row: WorkspaceSummary) {
  const { api, me } = usePortal()
  const allowed = row.owner_id === me?.subject.coder_user_id && me?.subject.status === 'active' &&
    row.status === 'running' && row.agent_status === 'connected'
  const identity = allowed ? row.owner_id + '/' + row.id : ''
  const connection = useAsync(async () => {
    if (!identity) return null
    const value = await api.getWorkspaceConnections(row.id)
    if (value.workspace_id !== row.id || value.workspace_status !== row.status) throw new Error('workspace changed')
    return { value, identity, asOf: Date.now() }
  }, [api, identity], identity)
  const [expired, setExpired] = useState(false)
  const retry = useRef(0)
  const invalid = useRef<typeof connection.data>(null)
  const asOf = connection.data?.asOf
  useEffect(() => { retry.current = 0 }, [identity])
  // Applications can become healthy well after the agent connects. Keep healthy
  // links usable while doing a bounded set of rechecks for the remaining apps.
  useEffect(() => {
    if (connection.error) {
      invalid.current = connection.data
      return
    }
    if (!asOf || !identity || invalid.current === connection.data) return
    const pending = connection.data?.value.items.some(i =>
      i.status === 'starting' || i.reason_code === 'app_unhealthy')
    if (!pending) retry.current = 0
    const interval = pending ? [4000, 6000, 10000, 15000][retry.current] ?? lifetime : lifetime
    let requested = false
    const renew = () => {
      if (Date.now() >= asOf + lifetime) setExpired(true)
      if (requested || Date.now() < asOf + interval || document.visibilityState !== 'visible') return
      requested = true
      if (pending) retry.current++
      connection.reload()
    }
    setExpired(false)
    const refresh = window.setTimeout(renew, Math.max(0, asOf + interval - Date.now()))
    const expire = window.setTimeout(renew, Math.max(0, asOf + lifetime - Date.now()))
    document.addEventListener('visibilitychange', renew)
    return () => {
      window.clearTimeout(refresh)
      window.clearTimeout(expire)
      document.removeEventListener('visibilitychange', renew)
    }
  }, [asOf, identity, connection.data, connection.reload, connection.error])
  const current = identity && connection.data?.identity === identity && !connection.error &&
    invalid.current !== connection.data && !expired && Date.now() < connection.data.asOf + lifetime ? connection.data.value : null
  return { ...connection, loading: connection.loading && !current, current }
}
