import { extraCapacityConflict, textLimit } from '../../lib/applications'
import { useRef, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { ApiError } from '../../api'
import type { AccessRequest } from '../../api/types'
import { gpuRequestLabel, requestGPUType } from '../../api/gpu'
import { requestTierView, tierLabel } from '../../lib/gpu_display'
import { useGPUTypes } from '../../hooks/useGPUTypes'
import { useAsync } from '../../hooks/useAsync'
import { cardChoices } from '../../lib/trainingOffer'
import { useTrainingAccess } from '../../portal/TrainingAccess'
import { usePortal } from '../../portal/PortalProvider'
import { usePage } from '../../components/PageControls'
import { useActivityRefresh } from '../../components/ActivityList'
import { Alert, EmptyState, ErrorState, Field, Modal, PageHeader, Pill, Section, Skeleton } from '../../components/ui'
import { formatDateTime, formatDuration, formatSpec } from '../../lib/format'
import { copy } from '../../i18n/zh'
import { refreshPortalData } from '../../lib/refresh'
import { AdminPersonalImagesSection } from '../../components/AdminPersonalImagesSection'
import './admin.css'

const labels = copy.admin
const localInput = (millis: number) => new Date(millis + 8 * 3600000).toISOString().slice(0,19)
const localMillis = (value: string) => Date.parse(value + '+08:00')

function windowError(from: number, until: number, duration: number) {
  if (!Number.isFinite(from) || !Number.isFinite(until)) return '请填写生效和到期时间'
  if (until <= from) return '到期时间应晚于生效时间'
  if (until <= Date.now()) return '到期时间已经过去'
  if (until - from > duration * 1000) return '授权时长不能超过 ' + formatDuration(duration)
  return ''
}

function limitConflict(error: unknown) {
  if (!(error instanceof ApiError)) return ''
  const details = error.details ?? (error.body as {details?: unknown} | null)?.details
  const reason = (details as {reason?: string} | null)?.reason
  if (error.status === 409 && reason === 'student_gpu_managed') return '该学生的长期额度由“管理权限”设置'
  if (error.status === 409 && reason === 'gpu_limit_changed') return '账号上限已变化'
  if ((error.status === 409 && reason === 'gpu_limit_required') ||
      (error.code === 'QUOTA_EXCEEDED' && reason === 'approved_gpu_count_exceeds_account_limit')) return '账号上限不足'
  return ''
}

function summary(item: AccessRequest, types: ReturnType<typeof useGPUTypes>) {
  const tier = requestTierView(item)
  if (tier) return tierLabel(tier)
  const model = requestGPUType(item)
  const count = item.spec.gpu_standard + item.spec.gpu_premium
  return formatSpec(item.spec) + (count && model ? ' · ' + gpuRequestLabel(model,count,types.get(model)) : '')
}

function member(item: AccessRequest) {
  const username = item.subject?.username
  const name = item.subject?.display_name
  if (!name || name === username) return username || item.subject_id.slice(0,8)
  return username ? name + ' · @' + username : name
}

interface DecisionProps {
  item: AccessRequest
  description: string
  current: boolean
  close: (notice?: string) => void
  reload: () => void
}

function Decision({ item, description, current, close, reload }: DecisionProps) {
  const { api, me } = usePortal()
  const tier = requestTierView(item)
  const needsBudget = !!tier && !tier.extra && !tier.training
  const training = useTrainingAccess()
  const sizes = tier?.training && training.profiles
    ? cardChoices(training.profiles, tier.tier).filter(n => n <= tier.count) : null
  const [approve, setApprove] = useState(true)
  const [reason, setReason] = useState('')
  const note = textLimit(reason)
  const [count, setCount] = useState(String(tier?.count ?? 1))
  const maxMinutes = Math.floor(item.duration_seconds / 60)
  const [runMinutes, setRunMinutes] = useState(String(maxMinutes))
  const minutes = Number(runMinutes)
  const validMinutes = !tier?.training || (Number.isInteger(minutes) && minutes >= 1 && minutes <= maxMinutes)
  const [confirmed, setConfirmed] = useState<number>()
  const [window, setWindow] = useState<{ start:string; end:string }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const sending = useRef(false)
  const budget = useAsync(async () => {
    if (!needsBudget) return null
    const user = await api.adminGetUser(item.subject_id)
    const limit = tier.tier === 'premium' ? user.limits.gpu_premium : user.limits.gpu_standard
    if (user.subject.coder_user_id !== item.subject_id || limit == null || !Number.isSafeInteger(limit) || limit < 0) {
      throw new Error('无法核实申请人的账号上限')
    }
    if (user.gpu_access_managed !== undefined && typeof user.gpu_access_managed !== 'boolean') {
      throw new Error('无法核实账号额度的管理方式')
    }
    return { limit, managed: user.gpu_access_managed === true }
  },[api,item.subject_id,needsBudget,tier?.tier])

  const account = !budget.loading && !budget.error ? budget.data : null
  const limit = account?.limit ?? null
  const cards = Number(count)
  const validCount = !tier || (Number.isInteger(cards) && cards >= 1 && cards <= tier.count &&
    (sizes === null || sizes.includes(cards)))
  const increase = needsBudget && limit != null && validCount && cards > limit
  const managedIncrease = increase && account?.managed === true
  const duration = tier?.training ? 86400 : item.duration_seconds
  const invalidTime = window ? windowError(localMillis(window.start),localMillis(window.end),duration) : ''
  const canApprove = !managedIncrease && validCount && validMinutes && !invalidTime && (!needsBudget || (limit != null && (!increase || confirmed === limit)))
  const unavailable = !current || !me || item.subject_id === me.subject.coder_user_id
  const blocked = busy || unavailable || !reason.trim() || note.excess > 0 || (approve && !canApprove)
  const conflict = limitConflict(error)
  const changed = extraCapacityConflict(error)
  const customWindow = () => {
    const start = Math.floor(Date.now()/1000)*1000
    setWindow(window ? undefined : {start:localInput(start), end:localInput(start+duration*1000)})
  }

  const submit = async () => {
    if (blocked || sending.current) return
    sending.current = true
    setBusy(true)
    setError(null)
    try {
      let result: AccessRequest
      if (approve) {
        const start = window ? localMillis(window.start) : Date.now()
        const end = window ? localMillis(window.end) : start + duration * 1000
        if (windowError(start,end,duration)) return
        result = (await api.approveRequest(item.id,{
          valid_from:new Date(start).toISOString(), valid_until:new Date(end).toISOString(), reason:reason.trim(),
          ...(tier ? {gpu_count:cards} : {}),
          ...(tier?.training ? { run_seconds:minutes * 60 } : {}),
          ...(increase && !managedIncrease && limit != null && confirmed === limit
            ? {gpu_limit_change:{pool:item.pool as string, expected:limit, desired:cards}} : {}),
        },crypto.randomUUID())).request
      } else {
        result = await api.rejectRequest(item.id,reason.trim(),crypto.randomUUID())
      }
      if (result.id !== item.id || result.subject_id !== item.subject_id || result.status !== (approve ? 'APPROVED' : 'REJECTED')) {
        reload()
        throw new Error('尚未确认审批结果，请刷新申请')
      }
      close((approve ? '已批准 ' : '已拒绝 ') + member(item) + ' 的申请')
      refreshPortalData()
    } catch (cause) {
      setError(cause)
      if (limitConflict(cause)) {
        setConfirmed(undefined)
        budget.reload()
      }
      reload()
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  return <Modal title={approve ? labels.approveTitle : labels.rejectTitle}
    description={description} onClose={() => { if (!sending.current) close() }}
    footer={<>
      <button type="button" className="btn btn-ghost" onClick={() => close()} disabled={busy}>{copy.common.cancel}</button>
      <button type="button" className="btn btn-secondary" onClick={() => {
        setApprove(!approve)
        setConfirmed(undefined)
        setReason('')
        setError(null)
      }} disabled={busy || unavailable}>{approve ? labels.rejectInstead : labels.approveInstead}</button>
      <button type="button" className={'btn ' + (approve ? 'btn-primary' : 'btn-danger')}
        onClick={submit} disabled={blocked}>{busy ? labels.submitting : approve ? labels.approveSubmit : labels.rejectSubmit}</button>
    </>}>
    <div className="decision-body">
      <p className="decision-purpose">{item.reason || '未填写用途'}</p>
      {unavailable && <Alert tone="warning" title="暂时无法处理这条申请">请关闭窗口，重新查看待审批列表。</Alert>}
      {approve && <>
        <div className="decision-time">
          <span>{tier?.training ? '可开始时段' : window ? '北京时间' : '批准后立即生效'} · {formatDuration(duration)}{window ? '以内' : ''}</span>
          <button type="button" className="btn btn-small btn-ghost" onClick={customWindow} disabled={busy}>
            {window ? '恢复默认时段' : '自定义时段'}
          </button>
        </div>
        {window && <div className="form-grid">
          <Field label={labels.validFrom} required>
            <input type="datetime-local" step={1} value={window.start} disabled={busy}
              onChange={e => setWindow({...window,start:e.target.value})} />
          </Field>
          <Field label={tier?.training ? '最晚开始时间' : labels.validUntil} required>
            <input type="datetime-local" step={1} value={window.end} disabled={busy}
              onChange={e => setWindow({...window,end:e.target.value})} />
          </Field>
        </div>}
        {invalidTime && <p role="alert" className="decision-error">{invalidTime}</p>}
        {tier && <>
          <Field label="批准 GPU 卡数" required>
            {sizes ? (
              <select value={count} disabled={busy || !sizes.length} onChange={e => setCount(e.target.value)}>
                {!validCount && <option value={count} disabled>请选择可用张数</option>}
                {sizes.map(n => <option key={n} value={n}>{n} 张</option>)}
              </select>
            ) : (
              <input type="number" min={1} max={tier.count} step={1} value={count} disabled={busy}
                onChange={e => {setConfirmed(undefined); setCount(e.target.value); if (changed) setError(null)}}/>
            )}
          </Field>
          {!validCount && <p role="alert" className="decision-error">
            {sizes ? (sizes.length ? '原组合暂不可用，请核对张数。' : '当前资源池没有可用的训练配置。')
              : '请填写 1 至 ' + tier.count + ' 的整数'}
          </p>}
          {needsBudget && budget.loading && <Skeleton lines={1}/>}
          {needsBudget && !!budget.error && <div className="decision-time">
            无法核实账号上限
            <button type="button" className="btn btn-small btn-ghost" onClick={budget.reload}>重新读取</button>
          </div>}
          {tier.training && <>
            <Field label="单次运行上限（分钟）" required hint={'最多 ' + maxMinutes + ' 分钟，等待显卡不计时。'}>
              <input type="number" min={1} max={maxMinutes} step={1} value={runMinutes} disabled={busy}
                aria-invalid={!validMinutes} onChange={e => setRunMinutes(e.target.value)} />
            </Field>
            {!validMinutes && <p role="alert" className="decision-error">请填写 1 至 {maxMinutes} 的整数分钟</p>}
          </>}
          {validCount && (tier.extra || limit != null) && <div className="decision-limit">
            <p>{tier.extra ? `额外授权 ${cards} 张，基础额度不变` : `当前上限：${limit} 张 · 本次所需上限：${cards} 张`}
              {' · 授权到：'}{window ? invalidTime ? '待确认' : formatDateTime(new Date(localMillis(window.end)).toISOString()) : '批准后 ' + formatDuration(duration)}</p>
            {managedIncrease ? <p role="alert" className="decision-error">
              这份旧申请不能提高学生的长期额度。{limit ? '请减少批准卡数，或让学生重新申请临时用卡。' : '请让学生重新申请临时用卡。'}
            </p> : increase ? <>
              <label className="checkbox-row">
                <input type="checkbox" checked={confirmed === limit} disabled={busy}
                  onChange={e => setConfirmed(e.target.checked && limit != null ? limit : undefined)}/>
                同时将账号上限提高到 {cards} 张
              </label>
              <p>本次授权会到期，账号上限提高后会保持。</p>
            </> : !tier.extra && <p>账号上限保持 {limit} 张</p>}
          </div>}
        </>}
      </>}
      <Field label={labels.decisionReason} required hint={note.hint}>
        <textarea rows={3} aria-invalid={note.excess > 0} value={reason} disabled={busy} onChange={e => setReason(e.target.value)} />
      </Field>
      {changed ? <p className="decision-error" role="alert">{changed}</p>
        : conflict ? <Alert tone="warning" title={conflict}>请核对新的上限或减少批准的卡数。</Alert>
        : error ? <ErrorState error={error} compact/> : null}
    </div>
  </Modal>
}

export function AdminApprovalsPage() {
  const { api, me } = usePortal()
  const types = useGPUTypes()
  const query = usePage({status:'PENDING'},cursor => api.adminListRequests({status:['PENDING'],cursor,limit:12}))
  useActivityRefresh(query.reload)
  const [selected, setSelected] = useState<AccessRequest>()
  const [notice, setNotice] = useState('')
  const rows = query.page?.items.filter(item => item.status === 'PENDING')

  return <>
    <PageHeader title={labels.approvalsTitle} actions={
      <button type="button" className="btn btn-ghost" onClick={refreshPortalData}><RefreshCw/>{copy.common.refresh}</button>
    }/>
    {notice && <Alert tone="success" title={notice}/>}
    <Section title="资源申请">
      {query.loading && !rows && <Skeleton lines={3}/>}
      {!!query.error && <ErrorState error={query.error} onRetry={query.reload}/>}
      {rows?.length === 0 && <EmptyState title={labels.noPending}/>}
      {rows?.map(item => {
        const own = item.subject_id === me?.subject.coder_user_id
        return <article key={item.id} className="decision-row">
          <div>
            <h3>{member(item)} {own && <Pill tone="neutral">{labels.yourRequest}</Pill>}</h3>
            <p>{summary(item,types)} · {formatDuration(item.duration_seconds)}</p>
            {item.reason && <p className="decision-purpose">{item.reason}</p>}
          </div>
          <time dateTime={item.created_at}>{formatDateTime(item.created_at)}</time>
          <button type="button" className="btn btn-primary" onClick={() => { setNotice(''); setSelected(item) }}
            disabled={own || !me} title={own ? labels.ownBlocked : undefined}>{labels.review}</button>
        </article>
      })}
      {query.pager}
    </Section>
    <AdminPersonalImagesSection />
    {selected && <Decision key={selected.id} item={selected} description={member(selected) + ' · ' + summary(selected,types) + ' · ' + formatDuration(selected.duration_seconds)}
      current={!!rows?.some(item => item.id === selected.id && item.subject_id === selected.subject_id)}
      close={message => {setSelected(undefined); if (message) setNotice(message)}} reload={query.reload}/>}
  </>
}
