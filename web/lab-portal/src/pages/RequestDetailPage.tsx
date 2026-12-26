import { requestUse, textLimit } from '../lib/applications'
import { useRef, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react'
import { formatSpec } from '../api/client'
import { gpuRequestLabel, requestGPUType } from '../api/gpu'
import { grantTierView, requestTierView, tierLabel } from '../lib/gpu_display'
import { useGPUTypes } from '../hooks/useGPUTypes'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { useWorkspaceReturn } from '../portal/WorkspaceDraft'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { canUseTrainingGrant, grantTaskLink } from '../lib/trainingCapacity'
import { grantTone, requestTone } from '../components/accessTone'
import { useActivityRefresh } from '../components/ActivityList'
import { ErrorState, Field, Modal, PageHeader, Pill, Skeleton } from '../components/ui'
import { formatDateTime, formatDuration, formatGrantPeriod, grantStateLabel, requestStatusLabel } from '../lib/format'
import { copy } from '../i18n/zh'
import { refreshPortalData } from '../lib/refresh'

const labels = copy.requestDetail

export function RequestDetailPage() {
  const { requestId = '' } = useParams<{ requestId: string }>()
  const { me } = usePortal()
  return <RequestDetail key={JSON.stringify([me?.subject.coder_user_id,requestId])} id={requestId} />
}

function RequestDetail({ id }: { id: string }) {
  const { api, me } = usePortal()
  const fromGrants = useLocation().state?.fromGrants === true
  const workspace = useWorkspaceReturn()
  const owner = me?.subject.coder_user_id
  const training = useTrainingAccess()
  const gpuTypes = useGPUTypes()
  const state = useAsync(async () => {
    const request = await api.getRequest(id)
    if (!owner || request.subject_id !== owner || request.id !== id) throw new Error('无法确认当前用户的申请')
    // Approval is historical. The related grant may have expired or been revoked since.
    const current = request.grant_id ? await api.getMe() : null
    const access = current && current.subject.coder_user_id === owner
      ? current.grants.find(g => g.subject_id === owner && g.id === request.grant_id && g.request_id === request.id) : undefined
    return { request, access }
  }, [api, owner, id])
  useActivityRefresh(state.reload)
  const [cancelOpen, setCancelOpen] = useState(false)
  const [reason, setReason] = useState('')
  const note = textLimit(reason)
  const [busy, setBusy] = useState(false)
  const [withdrawn, setWithdrawn] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const attempt = useRef<{ reason: string; key: string }>()
  const inFlight = useRef(false)

  const request = !state.error ? state.data?.request : undefined
  const access = state.data?.access
  const tier = request && requestTierView(request)
  const granted = access && grantTierView(access)
  const partial = granted && tier && request?.status === 'APPROVED' && (
    granted.count < tier.count || (granted.training && access?.run_seconds != null && access.run_seconds < request.duration_seconds)
  )
  const pending = request?.status === 'PENDING' && !withdrawn
  const gpu = request && requestGPUType(request)
  const cancel = async () => {
    if (!pending || note.excess || inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError(null)
    try {
      const message = reason.trim()
      if (attempt.current?.reason !== message) attempt.current = { reason: message, key: crypto.randomUUID() }
      const result = await api.cancelRequest(id, message, attempt.current.key)
      if (result.id !== id || result.subject_id !== owner || result.status !== 'CANCELLED') {
        throw new Error('未能确认申请已撤回')
      }
      setWithdrawn(true)
      setCancelOpen(false)
      refreshPortalData()
    } catch (failure) {
      setError(failure)
      state.reload()
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }

  return <div className="desk activity-detail">
    {workspace && request?.pool === workspace.fields.pool && requestUse(request) === 'workspace' && !request.workspace_id
      ? <Link className="activity-back" {...workspace.link}><ChevronLeft />返回创建工作区</Link>
      : <Link className="activity-back" to={fromGrants ? '/grants' : '/requests'}>
          <ChevronLeft />{fromGrants ? copy.grants.title : copy.requests.title}
        </Link>}
    <PageHeader title={labels.title}
      actions={pending && <>
        <button type="button" className="btn btn-ghost icon-button" aria-label="刷新申请" title="刷新申请"
          disabled={state.loading || busy} onClick={state.reload}><RefreshCw /></button>
        <button className="btn btn-secondary" onClick={() => setCancelOpen(true)}>{labels.withdraw}</button>
      </>} />
    {!state.data && state.loading && <Skeleton lines={5} />}
    {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
    {request && <section className="desk-panel">
      <header>
        <h2>{granted ? tierLabel(granted) : tier ? tierLabel(tier) : formatSpec(request.spec)}</h2>
        <Pill tone={requestTone(withdrawn ? 'CANCELLED' : request.status)}>
          {withdrawn ? labels.withdrawn : partial ? '部分批准' : requestStatusLabel(request.status)}
        </Pill>
      </header>
      <dl>
        {gpu && <div><dt>GPU 型号</dt><dd>{gpuRequestLabel(gpu,
          request.spec.gpu_standard + request.spec.gpu_premium, gpuTypes.get(gpu))}</dd></div>}
        {partial && tier && <div><dt>原申请</dt><dd>{tierLabel(tier)}</dd></div>}
        <div><dt>{labels.duration}</dt><dd>{formatDuration(request.duration_seconds)}</dd></div>
        <div><dt>{labels.submitted}</dt><dd>{formatDateTime(request.created_at)}</dd></div>
        {request.workspace_id && <div><dt>{labels.workspace}</dt><dd>
          <Link to={'/workspaces?selected=' + request.workspace_id}>查看工作区</Link>
        </dd></div>}
        <div><dt>{labels.purpose}</dt><dd>{request.reason || '—'}</dd></div>
        {request.decision && <>
          <div><dt>{request.status === 'CANCELLED' ? '撤回时间' : '审批时间'}</dt><dd>{formatDateTime(request.decision.decided_at)}</dd></div>
          {request.decision.reason && <div><dt>{request.status === 'CANCELLED' ? '撤回说明' : '审批意见'}</dt><dd>{request.decision.reason}</dd></div>}
        </>}
      </dl>
      {request.grant_id && <>
        <header className="activity-access">
          <h2>临时授权</h2>
          <Link to="/grants">我的授权<ChevronRight /></Link>
        </header>
        {access ? <dl>
          <div><dt>当前状态</dt><dd><Pill tone={grantTone(access.state)}>{grantStateLabel(access.state)}</Pill></dd></div>
          {granted?.training && access.dispatched_at
            ? <div><dt>调度时间</dt><dd>{formatDateTime(access.dispatched_at)}</dd></div>
            : <div><dt>{granted?.training ? '可开始时段' : '有效期'}</dt><dd>{formatGrantPeriod(access.valid_from, access.valid_until)}</dd></div>}
          {access.run_deadline && <div><dt>最迟结束</dt><dd>{formatDateTime(access.run_deadline)}</dd></div>}
          {!!access.run_seconds && <div><dt>最长运行时间</dt><dd>{formatDuration(access.run_seconds)}</dd></div>}
          {access.state === 'REVOKED' && access.revoke_reason && <div><dt>撤销原因</dt><dd>{access.revoke_reason}</dd></div>}
        </dl> : <p className="muted">当前授权状态暂不可用</p>}
        {request.status === 'APPROVED' && training.enabled && !training.error && !state.loading &&
          me && access && !request.workspace_id && canUseTrainingGrant(me, access) &&
          <Link className="btn btn-primary" {...grantTaskLink(access)}>新建 GPU 任务</Link>}
      </>}
      <details><summary>记录信息</summary>
        <dl>
          <div><dt>申请编号</dt><dd>{request.id}</dd></div>
          {request.grant_id && <div><dt>授权编号</dt><dd>{request.grant_id}</dd></div>}
          <div><dt>{labels.updated}</dt><dd>{formatDateTime(request.updated_at)}</dd></div>
        </dl>
      </details>
    </section>}
    {cancelOpen && pending && <Modal title={labels.withdrawConfirmTitle} description={labels.withdrawConfirmBody}
      onClose={() => { if (!busy) setCancelOpen(false) }}
      footer={<>
        <button type="button" className="btn btn-ghost" onClick={() => setCancelOpen(false)} disabled={busy}>{labels.keepPending}</button>
        <button type="button" className="btn btn-danger" onClick={cancel} disabled={busy || note.excess > 0}>{busy ? labels.withdrawing : labels.withdraw}</button>
      </>}>
      <Field label={labels.withdrawReason} hint={note.hint ?? labels.withdrawReasonHint}>
        <textarea rows={3} aria-invalid={note.excess > 0} value={reason} disabled={busy} onChange={event => setReason(event.target.value)} />
      </Field>
      {error ? <ErrorState error={error} compact /> : null}
    </Modal>}
  </div>
}
