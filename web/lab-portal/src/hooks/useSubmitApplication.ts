import { useRef, useState } from 'react'
import { ApiError } from '../api'
import type { AccessRequest, CreateRequest } from '../api/types'
import { extraCapacityConflict, requestUse } from '../lib/applications'
import { refreshPortalData } from '../lib/refresh'
import { usePortal } from '../portal/PortalProvider'

interface Receipt {
  record: AccessRequest
  existing: boolean
}

// A retry may receive the original pending row, including after a network
// interruption. A conflict about a different owner, pool or use is never ours.
function previous(body: CreateRequest, owner: string, error: ApiError) {
  const row = error.body as Partial<AccessRequest> | null
  if (
    !row?.id ||
    row.subject_id !== owner ||
    (row.pool && row.pool !== body.pool) ||
    requestUse(row) !== requestUse(body) ||
    !row.spec ||
    row.status?.toUpperCase() !== 'PENDING' ||
    !row.duration_seconds
  )
    return null
  return row as AccessRequest
}

export function useSubmitApplication(owner: string, reloadInventory: () => void) {
  const { api } = usePortal()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [direct, setDirect] = useState(false)
  const [result, setResult] = useState<Receipt>()
  const attempt = useRef<{ body: string; key: string }>()
  const inFlight = useRef(false)

  async function send(body: CreateRequest) {
    if (inFlight.current || direct || result) return
    inFlight.current = true
    setBusy(true)
    setError(null)
    try {
      const data = JSON.stringify(body)
      if (attempt.current?.body !== data) attempt.current = { body: data, key: crypto.randomUUID() }
      const record = await api.createRequest(body, attempt.current.key)
      setResult({ record, existing: false })
      refreshPortalData()
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) {
        if (requestUse(body) === 'workspace' && failure.details?.reason === 'approval_not_required') {
          setDirect(true)
          refreshPortalData()
          return
        }
        const record = previous(body, owner, failure)
        if (record) {
          setResult({ record, existing: true })
          return
        }
      }
      if (extraCapacityConflict(failure)) reloadInventory()
      setError(failure)
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }

  return { busy, result, error, direct, send, clearError: () => setError(null) }
}
