import { useState } from 'react'
import { ApiError } from '../../api'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { GrantTable } from '../../components/tables'
import { Alert, ErrorState, Field, Modal, PageHeader, Section, Skeleton } from '../../components/ui'
import type { Grant, GrantState } from '../../api/types'

const FILTERS: Array<{ label: string; value: GrantState | 'ALL' }> = [
  { label: 'All', value: 'ALL' },
  { label: 'Active', value: 'ACTIVE' },
  { label: 'Scheduled', value: 'SCHEDULED' },
  { label: 'Revoked', value: 'REVOKED' },
  { label: 'Expired', value: 'EXPIRED' },
]

export function AdminGrantsPage() {
  const { api } = usePortal()
  const [filter, setFilter] = useState<GrantState | 'ALL'>('ACTIVE')
  const state = useAsync(
    () => api.adminListGrants({ state: filter === 'ALL' ? undefined : [filter], limit: 100 }),
    [api, filter],
  )
  const users = useAsync(() => api.adminListUsers({ limit: 100 }), [api])
  const [selected, setSelected] = useState<Grant | null>(null)
  const [reason, setReason] = useState('')
  const [stopRunning, setStopRunning] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const nameFor = (subjectId: string): string => {
    const match = users.data?.items.find((user) => user.subject.coder_user_id === subjectId)
    return match?.subject.username ?? subjectId.slice(0, 8)
  }

  const revoke = async () => {
    if (!selected) return
    setBusy(true)
    setError(null)
    try {
      if (!reason.trim()) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'A revocation reason is required.' })
      await api.revokeGrant(selected.id, reason.trim(), stopRunning, crypto.randomUUID())
      setNotice(`Revoked grant ${selected.id.slice(0, 8)}…${stopRunning ? ' and requested a workspace stop.' : '.'}`)
      setSelected(null)
      setReason('')
      setStopRunning(false)
      state.reload()
    } catch (error) {
      setError(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader
        title="Grants"
        description="Inspect and revoke temporary access. Revocation takes effect immediately for new launches; stopping running workloads is an explicit, separate choice."
        actions={
          <button type="button" className="btn btn-ghost" onClick={() => { state.reload(); users.reload() }}>
            Refresh
          </button>
        }
      />

      {notice ? <Alert tone="success" title="Grant updated">{notice}</Alert> : null}

      <div className="filter-row" role="group" aria-label="Filter grants by state">
        {FILTERS.map((item) => (
          <button
            key={item.value}
            type="button"
            className={`chip${filter === item.value ? ' chip-active' : ''}`}
            aria-pressed={filter === item.value}
            onClick={() => setFilter(item.value)}
          >
            {item.label}
          </button>
        ))}
      </div>

      <Section title="Grants" description="Revoking does not delete Home, PVCs or quota records.">
        {state.loading ? <Skeleton lines={5} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data ? (
          <GrantTable
            items={state.data.items}
            empty={filter === 'ALL' ? 'No grants.' : `No ${filter.toLowerCase()} grants.`}
            extraColumn={{ header: 'Member', render: (grant) => <span className="mono">@{nameFor(grant.subject_id)}</span> }}
            actions={(grant) =>
              grant.state === 'ACTIVE' || grant.state === 'SCHEDULED' ? (
                <button
                  type="button"
                  className="btn btn-small btn-danger"
                  onClick={() => {
                    setSelected(grant)
                    setReason('')
                    setStopRunning(false)
                    setError(null)
                  }}
                >
                  Revoke
                </button>
              ) : null
            }
          />
        ) : null}
      </Section>

      {selected ? (
        <Modal
          title="Revoke grant"
          description={`Member @${nameFor(selected.subject_id)} · ${selected.spec.pool}`}
          onClose={() => setSelected(null)}
          footer={
            <>
              <button type="button" className="btn btn-ghost" onClick={() => setSelected(null)} disabled={busy}>
                Cancel
              </button>
              <button type="button" className="btn btn-danger" onClick={revoke} disabled={busy}>
                {busy ? 'Revoking…' : 'Revoke grant'}
              </button>
            </>
          }
        >
          <Field label="Reason" required hint="Recorded in the audit log.">
            <textarea rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          <label className="checkbox-row">
            <input type="checkbox" checked={stopRunning} onChange={(event) => setStopRunning(event.target.checked)} />
            <span>
              Also request that running workspaces using this grant are stopped
              <span className="muted small"> — disabled by default; uses the Coder lifecycle and never deletes Home.</span>
            </span>
          </label>
          {stopRunning ? (
            <Alert tone="warning" title="A stop request is not an immediate guarantee">
              The portal asks Coder to stop affected workspaces. GPUs are released only after the workload is actually
              gone; the audit log records the pending reclaim.
            </Alert>
          ) : null}
          {error ? <ErrorState error={error} compact /> : null}
        </Modal>
      ) : null}
    </>
  )
}
