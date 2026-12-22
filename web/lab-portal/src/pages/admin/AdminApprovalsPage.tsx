import { useEffect, useState } from 'react'
import { ApiError } from '../../api'
import type { AccessRequest, AdminUser } from '../../api/types'
import { formatSpec } from '../../api/client'
import { gpuRequestLabel, requestGPUType, requestGpuCount } from '../../api/gpu'
import { requestTierView, tierLabel } from '../../lib/gpu_display'
import { useGPUTypes } from '../../hooks/useGPUTypes'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { requestTone } from '../../components/tables'
import { Alert, EmptyState, ErrorState, Field, Modal, PageHeader, Pill, Section, Skeleton } from '../../components/ui'
import { formatDateTime, formatDuration, poolLabel } from '../../lib/format'
import { copy } from '../../i18n/zh'
import { refreshPortalData } from '../../lib/refresh'
import { AdminPersonalImagesSection } from '../../components/AdminPersonalImagesSection'

type Mode = 'approve' | 'reject'

function localInput(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function AdminApprovalsPage() {
  const { api, me } = usePortal()
  const gpuTypes = useGPUTypes()
  const state = useAsync(() => api.adminListRequests({ status: ['PENDING'], limit: 100 }), [api])
  const [selected, setSelected] = useState<AccessRequest | null>(null)
  const [mode, setMode] = useState<Mode>('approve')
  const [reason, setReason] = useState('')
  const [validFrom, setValidFrom] = useState('')
  const [approveCount, setApproveCount] = useState(1)
  const [requester, setRequester] = useState<AdminUser | null>(null)
  const [requesterError, setRequesterError] = useState<unknown>(null)
  const [requesterLoading, setRequesterLoading] = useState(false)
  const [validUntil, setValidUntil] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [adjustLimit, setAdjustLimit] = useState(false)

  const open = (request: AccessRequest, nextMode: Mode) => {
    setSelected(request)
    setMode(nextMode)
    setError(null)
    setReason('')
    const start = new Date()
    const end = new Date(start.getTime() + request.duration_seconds * 1000)
    setValidFrom(localInput(start))
    setValidUntil(localInput(end))
    setApproveCount(requestGpuCount(request))
    setAdjustLimit(false)
  }

  const close = () => {
    setSelected(null)
    setError(null)
    setBusy(false)
  }
  useEffect(() => {
    if (!selected || mode !== 'approve') return
    let active = true
    setRequester(null)
    setRequesterError(null)
    setRequesterLoading(true)
    api.adminGetUser(selected.subject_id).then((user) => {
      if (!active) return
      setRequester(user)
      setRequesterLoading(false)
    }).catch((reason) => {
      if (!active) return
      setRequesterError(reason)
      setRequesterLoading(false)
    })
    return () => { active = false }
  }, [selected, mode, api])

  const tierRequest = selected ? requestTierView(selected) != null : false
  const extraRequest = selected ? (selected as AccessRequest & { gpu_scope?: string }).gpu_scope === 'tier_extra' : false
  const accountLimit = requester ? (selected?.pool === 'gpu-premium' ? requester.limits.gpu_premium : requester.limits.gpu_standard) : null
  const limitKnown = requester !== null && accountLimit != null
  const requestCount = selected ? requestGpuCount(selected) : 1
  const maxApprove = Math.max(1, requestCount)
  const countValid = Number.isInteger(approveCount) && approveCount >= 1 && approveCount <= maxApprove
  const needsLimitChange = !extraRequest && tierRequest && limitKnown && accountLimit != null && approveCount > accountLimit
  const approvalEligible = extraRequest ? countValid : !tierRequest || (limitKnown && countValid && (!needsLimitChange || adjustLimit))
  const validityText = validUntil && !Number.isNaN(Date.parse(validUntil)) ? formatDateTime(new Date(validUntil).toISOString()) : '期限未填写'
  const errorDetails = error instanceof ApiError
    ? (error.details ?? (error.body as { details?: Record<string, unknown> } | null)?.details) as { reason?: string; current?: number; required?: number; pool?: string } | undefined
    : undefined
  const limitError = error instanceof ApiError && error.status === 409 && (errorDetails?.reason === 'gpu_limit_required' || errorDetails?.reason === 'gpu_limit_changed')

  useEffect(() => {
    if (!needsLimitChange) setAdjustLimit(false)
  }, [needsLimitChange])

  const submit = async () => {
    if (!selected) return
    setBusy(true)
    setError(null)
    try {
      if (mode === 'approve') {
        if (!reason.trim()) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'decision reason required' })
        if (tierRequest && !approvalEligible) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'invalid approved gpu count' })
        if (!validFrom || !validUntil) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'time window required' })
        if (Date.parse(validUntil) <= Date.parse(validFrom)) {
          throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'invalid time window' })
        }
        await api.approveRequest(
          selected.id,
          {
            valid_from: new Date(validFrom).toISOString(),
            valid_until: new Date(validUntil).toISOString(),
            reason: reason.trim(),
            ...(tierRequest ? { gpu_count: approveCount } : {}),
            ...(needsLimitChange && adjustLimit && accountLimit != null
              ? { gpu_limit_change: { pool: selected.pool as string, expected: accountLimit, desired: approveCount } }
              : {}),
          },
          crypto.randomUUID(),
        )
        setNotice(copy.admin.approvedNotice(selected.id.slice(0, 8)))
      } else {
        if (!reason.trim()) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'rejection reason required' })
        await api.rejectRequest(selected.id, reason.trim(), crypto.randomUUID())
        setNotice(copy.admin.rejectedNotice(selected.id.slice(0, 8)))
      }
      close()
      state.reload()
      refreshPortalData()
    } catch (reason) {
      setError(reason)
      const details = reason instanceof ApiError
        ? (reason.details ?? (reason.body as { details?: Record<string, unknown> } | null)?.details) as { reason?: string } | undefined
        : undefined
      const oldLimitError = reason instanceof ApiError && reason.code === 'QUOTA_EXCEEDED' && details?.reason === 'approved_gpu_count_exceeds_account_limit'
      const limitConflict = reason instanceof ApiError && reason.status === 409 && (details?.reason === 'gpu_limit_required' || details?.reason === 'gpu_limit_changed')
      if ((oldLimitError || limitConflict) && selected) {
        setAdjustLimit(false)
        state.reload()
        setRequester(null)
        setRequesterLoading(true)
        void api.adminGetUser(selected.subject_id).then((user) => { setRequester(user); setRequesterLoading(false) }).catch((err) => { setRequesterError(err); setRequesterLoading(false) })
      }
    } finally {
      setBusy(false)
    }
  }

  const items = state.data?.items ?? []
  const isOwnRequest = (request: AccessRequest): boolean => request.subject_id === me?.subject.coder_user_id

  return (
    <>
      <PageHeader
        title={copy.admin.approvalsTitle}
        description={copy.admin.approvalsDesc}
        actions={
          <button type="button" className="btn btn-ghost" onClick={state.reload}>
            {copy.common.refresh}
          </button>
        }
      />

      {notice ? (
        <Alert tone="success" title="已记录决定">
          {notice}
        </Alert>
      ) : null}

      <Section title={copy.admin.pendingTitle} description={copy.admin.pendingDesc}>
        {state.loading ? <Skeleton lines={5} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data && items.length === 0 ? <EmptyState title={copy.admin.noPending} hint={copy.admin.noPendingHint} /> : null}
        {items.length > 0 ? (
          <div className="queue">
            {items.map((request) => (
              <article key={request.id} className="queue-item">
                <div className="queue-main">
                  <div className="queue-top">
                    <span className="mono">{request.id.slice(0, 8)}…</span>
                    <Pill tone={requestTone(request.status)}>{copy.requestForm.statusPending}</Pill>
                    {isOwnRequest(request) ? <Pill tone="neutral">{copy.admin.yourRequest}</Pill> : null}
                    <span className="muted small">{formatDateTime(request.created_at)}</span>
                  </div>
                  <h3>
                    {request.subject?.display_name ?? request.subject?.username ?? '未知成员'}
                    <span className="muted small"> @{request.subject?.username ?? request.subject_id.slice(0, 8)}</span>
                  </h3>
                  <p className="muted">
                    {poolLabel(request.pool)} · {requestTierView(request) ? tierLabel(requestTierView(request)!) : formatSpec(request.spec)}{requestTierView(request) ? '' : request.spec.gpu_standard + request.spec.gpu_premium > 0 ? ` · ${gpuRequestLabel(requestGPUType(request), request.spec.gpu_standard + request.spec.gpu_premium, gpuTypes.get(requestGPUType(request) ?? ''))}` : ''} · {formatDuration(request.duration_seconds)}
                  </p>
                  <p className="queue-reason">{request.reason || '未填写用途。'}</p>
                </div>
                <div className="queue-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => open(request, 'approve')}
                    disabled={isOwnRequest(request)}
                    title={isOwnRequest(request) ? copy.admin.ownBlocked : undefined}
                  >
                    {copy.admin.review}
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : null}
      </Section>

      <AdminPersonalImagesSection />

      {selected ? (
        <Modal
          title={mode === 'approve' ? copy.admin.approveTitle : copy.admin.rejectTitle}
          description={`${selected.subject?.username ?? selected.subject_id.slice(0, 8)} · ${poolLabel(selected.pool)} · ${requestTierView(selected) ? tierLabel(requestTierView(selected)!) : formatSpec(selected.spec)}${requestTierView(selected) ? '' : selected.spec.gpu_standard + selected.spec.gpu_premium > 0 ? ` · ${gpuRequestLabel(requestGPUType(selected), selected.spec.gpu_standard + selected.spec.gpu_premium, gpuTypes.get(requestGPUType(selected) ?? ''))}` : ''}`}
          onClose={close}
          footer={
            <>
              <button type="button" className="btn btn-ghost" onClick={close} disabled={busy}>
                {copy.common.cancel}
              </button>
              {mode === 'approve' ? (
                <button type="button" className="btn btn-danger" onClick={() => setMode('reject')} disabled={busy}>
                  {copy.admin.rejectInstead}
                </button>
              ) : (
                <button type="button" className="btn btn-secondary" onClick={() => setMode('approve')} disabled={busy}>
                  {copy.admin.approveInstead}
                </button>
              )}
              <button
                type="button"
                className={`btn ${mode === 'approve' ? 'btn-primary' : 'btn-danger'}`}
                onClick={submit}
                disabled={busy || isOwnRequest(selected) || (tierRequest && !approvalEligible)}
              >
                {busy ? copy.admin.submitting : mode === 'approve' ? copy.admin.approveSubmit : copy.admin.rejectSubmit}
              </button>
            </>
          }
        >
          <dl className="definitions">
            <div className="definition">
              <dt>{copy.admin.requestDuration}</dt>
              <dd>{formatDuration(selected.duration_seconds)}</dd>
            </div>
            <div className="definition">
              <dt>{copy.admin.purpose}</dt>
              <dd>{selected.reason || '—'}</dd>
            </div>
          </dl>

          {mode === 'approve' ? (
            <>
              <div className="form-grid">
                <Field label={copy.admin.validFrom} required>
                  <input type="datetime-local" value={validFrom} onChange={(event) => setValidFrom(event.target.value)} />
                </Field>
                <Field label={copy.admin.validUntil} hint={copy.admin.validUntilHint} required>
                  <input type="datetime-local" value={validUntil} onChange={(event) => setValidUntil(event.target.value)} />
                </Field>
              </div>
              {(selected.pool === 'gpu-standard' || selected.pool === 'gpu-premium') ? (
                <>
                  <Field label="批准 GPU 卡数" hint={extraRequest ? `本次申请额外 ${requestGpuCount(selected)} 张；可批准更小数量，基础额度不占此数。` : `本次申请 ${requestGpuCount(selected)} 张；可批准更小数量。`} required>
                    <input
                      type="number"
                      min={1}
                      max={maxApprove}
                      value={approveCount}
                      onChange={(event) => {
                        const next = Number(event.target.value)
                        setApproveCount(next)
                        if (!limitKnown || next <= accountLimit!) setAdjustLimit(false)
                      }}
                      disabled={requesterError != null}
                    />
                  </Field>
                  <div className="alert alert-info" role="status">
                    <div className="alert-body">
                      <strong className="alert-title">账号上限与授权期限</strong>
                      <div className="alert-text">
                        <p>当前上限：{limitKnown ? `${accountLimit} 张` : '正在核实'} · {extraRequest ? `本次额外：${approveCount} 张` : `本次所需上限：${approveCount} 张`} · 授权到：{validityText}</p>
                        {!extraRequest && limitKnown && needsLimitChange ? (
                          <>
                            <label className="checkbox-row">
                              <input
                                type="checkbox"
                                checked={adjustLimit}
                                onChange={(event) => setAdjustLimit(event.target.checked)}
                                disabled={requesterLoading || requesterError != null || busy}
                              />
                              同时将账号上限提高到 {approveCount} 张
                            </label>
                            <p>提高后会保持；本次授权会到期，到期后授权归还。</p>
                            {!adjustLimit ? <p>账号上限不足，勾选同步调整后才能批准。</p> : null}
                          </>
                        ) : (
                          <p>账号上限保持{limitKnown ? ` ${accountLimit} 张` : '不变'}；本次授权会到期。</p>
                        )}
                      </div>
                    </div>
                  </div>
                </>
              ) : null}
              {requesterLoading ? <Alert tone="info" title="正在核实账号上限">读取申请人账号额度期间不能批准。</Alert> : null}
              {requesterError ? <Alert tone="warning" title="无法核实账号上限">管理员用户详情读取失败；不能批准，后端并发变化时以 409 为准。</Alert> : null}
              <Alert tone="info" title={copy.admin.approveInfoTitle}>
                {copy.admin.approveInfoBody}
              </Alert>
            </>
          ) : null}

          {isOwnRequest(selected) ? (
            <Alert tone="danger" title={copy.admin.ownBlockedTitle}>
              {copy.admin.ownBlockedBody}
            </Alert>
          ) : null}

          <Field label={copy.admin.decisionReason} required>
            <textarea rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          {error instanceof ApiError && error.code === 'QUOTA_EXCEEDED' && (error.details as { reason?: string } | null)?.reason === 'approved_gpu_count_exceeds_account_limit' ? <Alert tone="warning" title="批准数量超过账号上限">账号上限 {(error.details as { account_limit_cards?: number }).account_limit_cards ?? '未知'} 张；请调整账号额度或减少批准数量。</Alert> : null}
          {limitError ? <Alert tone="warning" title={errorDetails?.reason === 'gpu_limit_changed' ? '账号上限已变化' : '账号上限不足'}>
            {errorDetails?.reason === 'gpu_limit_changed'
              ? '已刷新当前上限，请重新确认本次调整后再批准。'
              : `当前上限 ${errorDetails?.current ?? (limitKnown ? accountLimit : '未知')} 张，本次需要 ${errorDetails?.required ?? approveCount} 张；请勾选同步调整后再批准。`}
          </Alert> : null}
          {error && !limitError ? <ErrorState error={error} compact /> : null}
        </Modal>
      ) : null}
    </>
  )
}
