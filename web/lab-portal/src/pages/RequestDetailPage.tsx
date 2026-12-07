import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { formatSpec } from '../api/client'
import { gpuRequestLabel, requestGPUType } from '../api/gpu'
import { requestTierView, tierLabel } from '../lib/gpu_display'
import { useGPUTypes } from '../hooks/useGPUTypes'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { requestTone } from '../components/tables'
import { Alert, ErrorState, Field, Modal, PageHeader, Pill, Section, Skeleton } from '../components/ui'
import { formatDateTime, formatDuration, poolLabel, requestStatusLabel } from '../lib/format'
import { copy } from '../i18n/zh'
import { refreshPortalData } from '../lib/refresh'

export function RequestDetailPage() {
  const { requestId } = useParams<{ requestId: string }>()
  const { api } = usePortal()
  const gpuTypes = useGPUTypes()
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
      refreshPortalData()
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
        title={copy.requestDetail.title}
        description={copy.requestDetail.subtitle}
        actions={
          <Link className="btn btn-ghost" to="/requests">
            {copy.common.backToRequests}
          </Link>
        }
      />

      {state.loading ? <Skeleton lines={5} /> : null}
      {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}

      {state.data ? (
        <>
          <Section
            title={copy.requestDetail.requestTitle(`${state.data.id.slice(0, 8)}…`)}
            actions={<Pill tone={requestTone(state.data.status)}>{requestStatusLabel(state.data.status)}</Pill>}
          >
            <dl className="definitions definitions-wide">
              <div className="definition">
                <dt>{copy.requestDetail.pool}</dt>
                <dd>{poolLabel(state.data.pool)}</dd>
              </div>
              <div className="definition">
                <dt>{copy.requestDetail.spec}</dt>
                <dd>{requestTierView(state.data) ? <>{tierLabel(requestTierView(state.data)!)}<div className="cell-sub">型号在创建时选择</div></> : formatSpec(state.data.spec)}</dd>
              </div>
              {state.data.spec.gpu_standard + state.data.spec.gpu_premium > 0 ? (
                <div className="definition">
                  <dt>GPU 型号</dt>
                  <dd>{gpuRequestLabel(requestGPUType(state.data), state.data.spec.gpu_standard + state.data.spec.gpu_premium, gpuTypes.get(requestGPUType(state.data) ?? ''))}</dd>
                </div>
              ) : null}
              <div className="definition">
                <dt>{copy.requestDetail.duration}</dt>
                <dd>{formatDuration(state.data.duration_seconds)}</dd>
              </div>
              <div className="definition">
                <dt>{copy.requestDetail.submitted}</dt>
                <dd>{formatDateTime(state.data.created_at)}</dd>
              </div>
              <div className="definition">
                <dt>{copy.requestDetail.updated}</dt>
                <dd>{formatDateTime(state.data.updated_at)}</dd>
              </div>
              <div className="definition">
                <dt>{copy.requestDetail.workspace}</dt>
                <dd>{state.data.workspace_id ? <span className="mono">{state.data.workspace_id}</span> : copy.requestDetail.notBound}</dd>
              </div>
              <div className="definition definition-full">
                <dt>{copy.requestDetail.purpose}</dt>
                <dd>{state.data.reason || '—'}</dd>
              </div>
            </dl>
          </Section>

          {state.data.decision ? (
            <Section title={copy.requestDetail.decisionTitle}>
              <dl className="definitions">
                <div className="definition">
                  <dt>{copy.requestDetail.decision}</dt>
                  <dd>{requestStatusLabel(state.data.status)}</dd>
                </div>
                <div className="definition">
                  <dt>{copy.requestDetail.decidedAt}</dt>
                  <dd>{formatDateTime(state.data.decision.decided_at)}</dd>
                </div>
                <div className="definition definition-full">
                  <dt>{copy.requestDetail.reason}</dt>
                  <dd>{state.data.decision.reason || '—'}</dd>
                </div>
              </dl>
            </Section>
          ) : null}

          <Section title={copy.requestDetail.accessTitle} description={copy.requestDetail.accessDesc}>
            {state.data.grant_id ? (
              <Alert tone="info" title={copy.requestDetail.grantIssued}>
                {copy.requestDetail.grantIssuedBody}（{copy.grants.colGrant} <span className="mono">{state.data.grant_id}</span>）
              </Alert>
            ) : (
              <p className="muted">{copy.requestDetail.noGrant}</p>
            )}
            <p className="quota-footnote">{copy.requestDetail.expiryNote}</p>
          </Section>

          {state.data.status === 'PENDING' ? (
            <Section title={copy.requestDetail.withdrawTitle} description={copy.requestDetail.withdrawDesc}>
              {error ? <ErrorState error={error} compact /> : null}
              <div className="form-actions">
                <button type="button" className="btn btn-danger" onClick={() => setCancelOpen(true)}>
                  {copy.requestDetail.withdraw}
                </button>
              </div>
            </Section>
          ) : null}

          {cancelOpen ? (
            <Modal
              title={copy.requestDetail.withdrawConfirmTitle}
              description={copy.requestDetail.withdrawConfirmBody}
              onClose={() => setCancelOpen(false)}
              footer={
                <>
                  <button type="button" className="btn btn-ghost" onClick={() => setCancelOpen(false)} disabled={busy}>
                    {copy.requestDetail.keepPending}
                  </button>
                  <button type="button" className="btn btn-danger" onClick={cancel} disabled={busy}>
                    {busy ? copy.requestDetail.withdrawing : copy.requestDetail.withdraw}
                  </button>
                </>
              }
            >
              <Field label={copy.requestDetail.withdrawReason} hint={copy.requestDetail.withdrawReasonHint}>
                <textarea rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
              </Field>
            </Modal>
          ) : null}
        </>
      ) : null}
    </>
  )
}
