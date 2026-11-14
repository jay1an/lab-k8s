import { useState } from 'react'
import { ApiError } from '../../api'
import type { AccessRequest } from '../../api/types'
import { formatSpec } from '../../api/client'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { requestTone } from '../../components/tables'
import { Alert, ErrorState, Field, Modal, PageHeader, Pill, Section, Skeleton, EmptyState } from '../../components/ui'
import { formatDateTime, formatDuration, poolLabel } from '../../lib/format'

type Mode = 'approve' | 'reject'

function localInput(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function AdminApprovalsPage() {
  const { api, me } = usePortal()
  const state = useAsync(() => api.adminListRequests({ status: ['PENDING'], limit: 100 }), [api])
  const [selected, setSelected] = useState<AccessRequest | null>(null)
  const [mode, setMode] = useState<Mode>('approve')
  const [reason, setReason] = useState('')
  const [validFrom, setValidFrom] = useState('')
  const [validUntil, setValidUntil] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const open = (request: AccessRequest, nextMode: Mode) => {
    setSelected(request)
    setMode(nextMode)
    setError(null)
    setReason('')
    const start = new Date()
    const end = new Date(start.getTime() + request.duration_seconds * 1000)
    setValidFrom(localInput(start))
    setValidUntil(localInput(end))
  }

  const close = () => {
    setSelected(null)
    setError(null)
    setBusy(false)
  }

  const submit = async () => {
    if (!selected) return
    setBusy(true)
    setError(null)
    try {
      if (mode === 'approve') {
        if (!reason.trim()) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'A decision reason is required.' })
        if (!validFrom || !validUntil) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'Valid-from and valid-until are required.' })
        if (Date.parse(validUntil) <= Date.parse(validFrom)) {
          throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'Valid-until must be later than valid-from.' })
        }
        await api.approveRequest(
          selected.id,
          {
            valid_from: new Date(validFrom).toISOString(),
            valid_until: new Date(validUntil).toISOString(),
            reason: reason.trim(),
          },
          crypto.randomUUID(),
        )
        setNotice(`Approved request ${selected.id.slice(0, 8)}… and issued a grant.`)
      } else {
        if (!reason.trim()) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'A rejection reason is required.' })
        await api.rejectRequest(selected.id, reason.trim(), crypto.randomUUID())
        setNotice(`Rejected request ${selected.id.slice(0, 8)}….`)
      }
      close()
      state.reload()
    } catch (reason) {
      setError(reason)
    } finally {
      setBusy(false)
    }
  }

  const items = state.data?.items ?? []
  const isOwnRequest = (request: AccessRequest): boolean => request.subject_id === me?.subject.coder_user_id

  return (
    <>
      <PageHeader
        title="Approval queue"
        description="Decide pending requests. Approval issues a time-limited grant; only one approval of the same request succeeds."
        actions={
          <button type="button" className="btn btn-ghost" onClick={state.reload}>
            Refresh
          </button>
        }
      />

      {notice ? <Alert tone="success" title="Decision recorded">{notice}</Alert> : null}

      <Section title="Pending requests" description="Oldest first.">
        {state.loading ? <Skeleton lines={5} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data && items.length === 0 ? (
          <EmptyState title="No pending requests" hint="New requests appear here as members submit them." />
        ) : null}
        {items.length > 0 ? (
          <div className="queue">
            {items.map((request) => (
              <article key={request.id} className="queue-item">
                <div className="queue-main">
                  <div className="queue-top">
                    <span className="mono">{request.id.slice(0, 8)}…</span>
                    <Pill tone={requestTone(request.status)}>Pending</Pill>
                    {isOwnRequest(request) ? <Pill tone="neutral">Your request</Pill> : null}
                    <span className="muted small">{formatDateTime(request.created_at)}</span>
                  </div>
                  <h3>
                    {request.subject?.display_name ?? request.subject?.username ?? 'Unknown member'}
                    <span className="muted small"> @{request.subject?.username ?? request.subject_id.slice(0, 8)}</span>
                  </h3>
                  <p className="muted">
                    {poolLabel(request.pool)} · {formatSpec(request.spec)} · {formatDuration(request.duration_seconds)}
                  </p>
                  <p className="queue-reason">{request.reason || 'No purpose provided.'}</p>
                </div>
                <div className="queue-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => open(request, 'approve')}
                    disabled={isOwnRequest(request)}
                    title={isOwnRequest(request) ? 'You cannot decide your own request' : undefined}
                  >
                    Review
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : null}
      </Section>

      {selected ? (
        <Modal
          title={mode === 'approve' ? 'Approve request' : 'Reject request'}
          description={`${selected.subject?.username ?? selected.subject_id.slice(0, 8)} · ${poolLabel(selected.pool)} · ${formatSpec(selected.spec)}`}
          onClose={close}
          footer={
            <>
              <button type="button" className="btn btn-ghost" onClick={close} disabled={busy}>
                Cancel
              </button>
              {mode === 'approve' ? (
                <button type="button" className="btn btn-danger" onClick={() => setMode('reject')} disabled={busy}>
                  Reject instead
                </button>
              ) : (
                <button type="button" className="btn btn-secondary" onClick={() => setMode('approve')} disabled={busy}>
                  Approve instead
                </button>
              )}
              <button
                type="button"
                className={`btn ${mode === 'approve' ? 'btn-primary' : 'btn-danger'}`}
                onClick={submit}
                disabled={busy || isOwnRequest(selected)}
              >
                {busy ? 'Submitting…' : mode === 'approve' ? 'Approve and issue grant' : 'Reject request'}
              </button>
            </>
          }
        >
          <dl className="definitions">
            <div className="definition">
              <dt>Requested duration</dt>
              <dd>{formatDuration(selected.duration_seconds)}</dd>
            </div>
            <div className="definition">
              <dt>Purpose</dt>
              <dd>{selected.reason || '—'}</dd>
            </div>
          </dl>

          {mode === 'approve' ? (
            <>
              <div className="form-grid">
                <Field label="Valid from" required>
                  <input type="datetime-local" value={validFrom} onChange={(event) => setValidFrom(event.target.value)} />
                </Field>
                <Field label="Valid until" required hint="The grant cannot be used after this instant.">
                  <input type="datetime-local" value={validUntil} onChange={(event) => setValidUntil(event.target.value)} />
                </Field>
              </div>
              <Alert tone="info" title="Approval is not a reservation">
                The grant allows a workspace up to this size during the time window. Quota, Home readiness and free
                capacity are still checked when the workspace starts.
              </Alert>
            </>
          ) : null}

          {selected && isOwnRequest(selected) ? (
            <Alert tone="danger" title="You cannot decide your own request">
              Another Platform Admin must review it. The service also rejects self-approval, so this is not only a
              disabled button.
            </Alert>
          ) : null}

          <Field label="Decision reason" required>
            <textarea rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          {error ? <ErrorState error={error} compact /> : null}
        </Modal>
      ) : null}
    </>
  )
}
