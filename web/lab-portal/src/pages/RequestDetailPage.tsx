import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { formatSpec } from '../api/client'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { requestTone } from '../components/tables'
import { Alert, ErrorState, Field, Modal, PageHeader, Pill, Section, Skeleton } from '../components/ui'
import { formatDateTime, formatDuration, poolLabel, requestStatusLabel } from '../lib/format'

export function RequestDetailPage() {
  const { requestId } = useParams<{ requestId: string }>()
  const { api } = usePortal()
  const state = useAsync(() => api.getRequest(requestId ?? ''), [api, requestId])
  const [cancelOpen, setCancelOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const cancel = async () => {
    if (!state.data) return
    setBusy(true)
    setError(null)
    try {
      await api.cancelRequest(state.data.id, reason, crypto.randomUUID())
      setCancelOpen(false)
      setReason('')
      state.reload()
    } catch (reason) {
      setError(reason)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader
        title="Request details"
        description="Status, decision and the grant issued for this request."
        actions={
          <Link className="btn btn-ghost" to="/requests">
            Back to requests
          </Link>
        }
      />

      {state.loading ? <Skeleton lines={5} /> : null}
      {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}

      {state.data ? (
        <>
          <Section
            title={`Request ${state.data.id.slice(0, 8)}…`}
            actions={<Pill tone={requestTone(state.data.status)}>{requestStatusLabel(state.data.status)}</Pill>}
          >
            <dl className="definitions definitions-wide">
              <div className="definition">
                <dt>Pool</dt>
                <dd>{poolLabel(state.data.pool)}</dd>
              </div>
              <div className="definition">
                <dt>Specification</dt>
                <dd>{formatSpec(state.data.spec)}</dd>
              </div>
              <div className="definition">
                <dt>Requested duration</dt>
                <dd>{formatDuration(state.data.duration_seconds)}</dd>
              </div>
              <div className="definition">
                <dt>Submitted</dt>
                <dd>{formatDateTime(state.data.created_at)}</dd>
              </div>
              <div className="definition">
                <dt>Last update</dt>
                <dd>{formatDateTime(state.data.updated_at)}</dd>
              </div>
              <div className="definition">
                <dt>Workspace</dt>
                <dd>{state.data.workspace_id ? <span className="mono">{state.data.workspace_id}</span> : 'Not bound'}</dd>
              </div>
              <div className="definition definition-full">
                <dt>Purpose</dt>
                <dd>{state.data.reason || '—'}</dd>
              </div>
            </dl>
          </Section>

          {state.data.decision ? (
            <Section title="Decision">
              <dl className="definitions">
                <div className="definition">
                  <dt>Decision</dt>
                  <dd>{state.data.status === 'CANCELLED' ? 'Withdrawn' : requestStatusLabel(state.data.status)}</dd>
                </div>
                <div className="definition">
                  <dt>Decided at</dt>
                  <dd>{formatDateTime(state.data.decision.decided_at)}</dd>
                </div>
                <div className="definition definition-full">
                  <dt>Reason</dt>
                  <dd>{state.data.decision.reason || '—'}</dd>
                </div>
              </dl>
            </Section>
          ) : null}

          <Section title="Access and expiry" description="Approval issues a scoped grant; it is not a physical reservation.">
            {state.data.grant_id ? (
              <Alert tone="info" title="A grant was issued">
                Grant <span className="mono">{state.data.grant_id}</span>. See <Link className="link" to="/grants">My grants</Link> for
                its window and remaining uses. Launch still requires an admission check against quota and free capacity.
              </Alert>
            ) : (
              <p className="muted">No grant is attached yet. Pending requests do not grant access.</p>
            )}
            <p className="quota-footnote">
              When a grant expires or is revoked, new launches, restarts and upward resizes are refused. Running
              workloads are not stopped automatically in the first phase: the backend records the pending reclaim and an
              admin decides. Data in Persistent Home is never deleted by grant expiry.
            </p>
          </Section>

          {state.data.status === 'PENDING' ? (
            <Section title="Withdraw this request" description="Only pending requests can be withdrawn.">
              {error ? <ErrorState error={error} compact /> : null}
              <div className="form-actions">
                <button type="button" className="btn btn-danger" onClick={() => setCancelOpen(true)}>
                  Withdraw request
                </button>
              </div>
            </Section>
          ) : null}

          {cancelOpen ? (
          <Modal
            title="Withdraw this request?"
            description="The request becomes Withdrawn. You can submit a new request afterwards."
            onClose={() => setCancelOpen(false)}
            footer={
              <>
                <button type="button" className="btn btn-ghost" onClick={() => setCancelOpen(false)} disabled={busy}>
                  Keep pending
                </button>
                <button type="button" className="btn btn-danger" onClick={cancel} disabled={busy}>
                  {busy ? 'Withdrawing…' : 'Withdraw'}
                </button>
              </>
            }
          >
            <Field label="Reason" hint="Optional. Visible to admins in the audit trail.">
              <textarea rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
            </Field>
          </Modal>
          ) : null}
        </>
      ) : null}
    </>
  )
}
