import { useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronLeft, Minus, Plus } from 'lucide-react'
import { ApiError } from '../api'
import { formatSpec } from '../api/client'
import type { AccessRequest, CreateRequest, Me, ResourceSpec } from '../api/types'
import { usePortal } from '../portal/PortalProvider'
import { useWorkspaceReturn } from '../portal/WorkspaceDraft'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { hasTaskAccess, poolFor } from '../lib/trainingCapacity'
import { validProfile } from '../lib/trainingHardware'
import type { TrainingTier } from '../api/training'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { useExtraCapacity } from '../hooks/useExtraCapacity'
import { extraCapacityConflict, purposeLimit, requestUse, textLimit } from '../lib/applications'
import { usePendingRequest } from '../hooks/usePendingRequest'
import { Alert, EmptyState, ErrorState, Field, PageHeader, Pill, Skeleton } from '../components/ui'
import { formatBytes, formatDateTime, formatDuration } from '../lib/format'
import { cpuCreationBlocker } from '../lib/pool_access'
import { requestTierView, tierLabel } from '../lib/gpu_display'
import { copy } from '../i18n/zh'
import { refreshPortalData } from '../lib/refresh'
import './overview.css'
import './setup.css'
import './application.css'

const labels = copy.requestForm
const pools = ['gpu-standard', 'gpu-premium', 'cpu'] as const
type Choice = (typeof pools)[number]
const names = { 'gpu-standard': '标准 GPU', 'gpu-premium': '高级 GPU', cpu: 'CPU 工作区' }

export function NewRequestPage() {
  const { me } = usePortal()
  const training = useTrainingAccess()
  const workspace = useWorkspaceReturn()
  const [params, setParams] = useSearchParams()
  if (!me) return null
  const taskTier = params.get('pool') === 'gpu-premium' ? 'premium' : 'standard'
  const taskPool = poolFor(taskTier)
  const task = params.get('pool') === taskPool && params.get('for') === 'training'
  const taskCards = Number(params.get('cards') ?? '1')
  const minutes = Number(params.get('minutes') ?? Number(params.get('hours')) * 60)
  const suggestion = Number.isInteger(minutes) && minutes >= 1 && minutes <= 1440 ? minutes : 60
  if (task) {
    if (training.pending) return <Skeleton />
    if (training.error) return <ErrorState error={training.error} onRetry={training.retry} />
    if (!training.enabled) return <EmptyState title="当前账号未开通 GPU 任务" action={<Link to="/requests">我的申请</Link>} />
    const supported = training.profiles?.some(p => validProfile(p) && p.gpu_tier === taskTier && p.max_cards >= taskCards)
      ?? (taskTier === 'standard' && taskCards === 1)
    if (!supported || !Number.isInteger(taskCards) || taskCards < 1)
      return <EmptyState title="当前没有匹配的单机配置" action={<Link to="/training/new">重新选卡</Link>} />
    if (!me.pools.some(p=>p.id === taskPool && p.open) || !me.pools.some(p=>p.id === 'cpu' && p.open))
      return <EmptyState title="训练资源暂未开放" action={<Link to="/training">GPU 任务</Link>} />
  }
  const available = pools.filter(value => me.pools.some(item => item.id === value))
  const pick = available.find(value => value === params.get('pool')) ??
    available.find(value => me.pools.some(item => item.id === value && item.open)) ?? available[0]
  const [pool] = me.pools.filter(item => item.id === pick)
  const maxHours = pool?.max_lease_seconds ? Math.min(720, Math.floor(pool.max_lease_seconds / 3600)) : 720
  const cpu = me.pools.find(item => item.id === 'cpu')
  const cpuDirect = cpu?.open && !cpu.requires_approval_for.includes(me.subject.tier)
  const blocker = cpuDirect ? cpuCreationBlocker(me, cpu) : null
  const selector = available.length > 1 && <Field label="工作区类型">
    <select aria-label="工作区类型" value={pick} onChange={event => setParams({pool: event.target.value}, {replace:true})}>
      {available.map(value => {
        const target = me.pools.find(item => item.id === value)
        return <option key={value} value={value} disabled={!target?.open || (value === 'cpu' && !!blocker)}>
          {names[value]}{!target?.open ? '（未开放）' : ''}
        </option>
      })}
    </select>
  </Field>
  return <div className="setup application">
    {workspace && !task
      ? <Link className="setup-back" {...workspace.link}><ChevronLeft />返回创建工作区</Link>
      : <Link className="setup-back" to="/requests"><ChevronLeft />我的申请</Link>}
    <PageHeader title={task ? '申请 GPU 任务额度' : labels.title} />
    {!pool || !pool.open ? <section className="desk-panel setup-form">
      {selector}
      <Alert tone="warning" title="该资源池未开放">{pool?.closed_reason || '当前没有可申请的资源。'}</Alert>
    </section> : pick === 'cpu' && cpuDirect ? <section className="desk-panel setup-form">
      {selector}
      {blocker ? <><Alert tone="warning" title="暂时无法创建 CPU 工作区">{blocker}</Alert>
        <div><Link className="btn btn-secondary" to="/storage">查看个人磁盘</Link></div></> :
        <CpuAccess me={me} />}
    </section> : task ? <TrainingApplication me={me} tier={taskTier} count={taskCards} minutes={suggestion} /> :
      <Application key={me.subject.coder_user_id + '/' + pick} me={me} pool={pick} maxHours={maxHours} selector={selector} />}
  </div>
}

function TrainingApplication({me, minutes, tier, count}: {
  me: Me; minutes: number; tier: TrainingTier; count: number
}) {
  useVisibleMeRefresh(30_000)
  if (hasTaskAccess(me, count, tier, minutes)) return <section className="desk-panel setup-form">
    <h2>已有匹配的训练额度</h2>
    <div className="application-actions">
      <Link className="btn btn-ghost" to="/grants">我的授权</Link>
      <Link className="btn btn-primary" to="/training/new">新建 GPU 任务</Link>
    </div>
  </section>
  return <Application key={[me.subject.coder_user_id, tier, count, minutes].join('-')} me={me} pool={poolFor(tier)}
    maxHours={24} taskMinutes={minutes} taskCards={count} selector={null} />
}

function CpuAccess({me}: {me:Me}) {
  const { limits, usage, reserved, effective } = me.usage
  const cpu = (v?: number | null) => v == null ? '未知' : v / 1000 + ' vCPU'
  const occupied = (a?:number | null, b?:number | null) => a == null || b == null ? null : a+b
  return <>
    <header><h2>CPU 池无需审批</h2></header>
    <table className="allocation-table">
      <caption>账号资源占用</caption>
      <thead><tr><th>资源</th><th>总额</th><th>已占</th><th>可用</th></tr></thead>
      <tbody>
        <tr><th>CPU</th><td>{cpu(limits?.cpu_millicores)}</td><td>{cpu(occupied(usage?.cpu_millicores, reserved?.cpu_millicores))}</td>
          <td>{cpu(effective?.cpu_millicores)}</td></tr>
        <tr><th>内存</th><td>{formatBytes(limits?.memory_bytes)}</td><td>{formatBytes(occupied(usage?.memory_bytes, reserved?.memory_bytes))}</td>
          <td>{formatBytes(effective?.memory_bytes)}</td></tr>
      </tbody>
    </table>
    <span className="muted small">停止空闲工作区可释放占用。单个工作区超出总额时，请联系管理员提额。</span>
    <div className="application-actions">
      <Link to="/workspaces" className="btn btn-secondary">前往工作区</Link>
      <Link to="/workspaces/new?pool=cpu" className="btn btn-primary">创建工作区</Link>
    </div>
  </>
}

function Application({ me, pool, maxHours, selector, taskMinutes, taskCards = 1 }: {
  me: Me
  taskMinutes?: number
  taskCards?: number
  pool: Choice
  maxHours: number
  selector: React.ReactNode
}) {
  const { api } = usePortal()
  const cpu = pool === 'cpu'
  const task = taskMinutes != null && !cpu
  const workspace = useWorkspaceReturn()
  const setup = !task && workspace?.fields.pool === pool ? workspace.fields : null
  const base = pool === 'gpu-premium' ? me.usage.limits?.gpu_premium : me.usage.limits?.gpu_standard
  const owner = me.subject.coder_user_id
  const use = task ? 'training' : 'workspace'
  const pending = usePendingRequest(pool, use)
  const inventory = useExtraCapacity(me, task || cpu ? null : pool)
  const maxCards = inventory.data ?? 16
  const maxDuration = task ? 1440 : maxHours
  const [duration, setDuration] = useState(String(taskMinutes ?? Math.min(maxHours, cpu ? 24 : pool === 'gpu-premium' ? 4 : 6)))
  const [gpu, setGpu] = useState(String(Math.max(1, (setup?.gpuCount ?? 1) - (base ?? 0))))
  const [vcpu, setVcpu] = useState(setup?.cpu ?? '2')
  const [memory, setMemory] = useState(setup?.memory ?? '8')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [attempted, setAttempted] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [direct, setDirect] = useState(false)
  const [result, setResult] = useState<{ record:AccessRequest; existing:boolean }>()
  const attempt = useRef<{ body:string; key:string }>()
  const inFlight = useRef(false)
  const spec:ResourceSpec = { cpu_millicores:Math.round(Number(vcpu)*1000), memory_bytes:Math.round(Number(memory)*1024**3),
    gpu_standard:0, gpu_premium:0 }
  const cards = task ? taskCards : Number(gpu)
  const validCount = Number.isInteger(cards) && cards >= 1 && cards <= maxCards
  const validTime = Number.isFinite(+duration) && +duration >= 1 && +duration <= maxDuration && (!task || Number.isInteger(+duration))
  const message = reason.trim()
  const purpose = textLimit(message, purposeLimit)
  const validation = !cpu && !validCount ? '请输入 1 至 ' + maxCards + ' 之间的整卡数。'
    : cpu && !(+vcpu >= 0.25 && +vcpu <= 64) ? 'CPU 需在 0.25 至 64 vCPU 之间。'
    : cpu && !(+memory >= 0.5 && +memory <= 512) ? '内存需在 0.5 至 512 GiB 之间。'
    : !validTime ? task ? '请填写 1 至 1440 之间的整数分钟。' : '时长需在 1 至 ' + maxHours + ' 小时之间。'
    : !message ? '请填写申请用途。'
    : purpose.excess ? '用途过长，请保留 ' + purposeLimit + ' 个字符以内。' : null

  const changed = extraCapacityConflict(error)
  const submit = async () => {
    if (inFlight.current || (pending.data && !pending.error) || direct || result || (task && (pending.loading || pending.error))) return
    setAttempted(true)
    if (validation) return
    inFlight.current = true
    setBusy(true)
    setError(null)
    const body: CreateRequest = {
      pool, duration_seconds:Math.round(+duration * (task ? 60 : 3600)), reason:message,
      ...(cpu ? {spec} : {gpu_tier:pool === 'gpu-premium' ? 'premium' : 'standard', gpu_scope:task ? 'training' : 'tier_extra', gpu_count:cards}),
    }
    try {
      const data = JSON.stringify(body)
      if (attempt.current?.body !== data) attempt.current = { body:data, key:crypto.randomUUID() }
      const record = await api.createRequest(body, attempt.current.key)
      setResult({record, existing:false})
      refreshPortalData()
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) {
        const record = failure.body as Partial<AccessRequest> | null
        if (failure.details?.reason === 'approval_not_required') {
          setDirect(true)
          return
        }
        // A response cached by an older release may belong to the other workflow.
        if (record?.id && record.subject_id === owner && (!record.pool || record.pool === pool) &&
            requestUse(record) === use &&
            record.spec && record.status?.toUpperCase() === 'PENDING' && record.duration_seconds) {
          setResult({record:record as AccessRequest, existing:true})
          return
        }
      }
      if (extraCapacityConflict(failure)) inventory.reload()
      setError(failure)
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }

  const receipt = result ?? (pending.data && !busy && !pending.error ? {record:pending.data,existing:true} : undefined)
  if (receipt) return <Receipt record={receipt.record} existing={receipt.existing} selector={receipt.existing ? selector : null} />
  if (task && !busy && pending.error) return <ErrorState error={pending.error} onRetry={pending.reload} />
  if (task && !busy && pending.loading) return <Skeleton />
  if (maxCards === 0 && !busy && !task && !cpu) return <section className="desk-panel setup-form">
    {selector}
    <Alert title="暂无额外显卡可申请" tone="warning">
      <Link to="/grants">查看我的授权</Link>
    </Alert>
  </section>
  if (direct) return <section className="desk-panel setup-form">
    <h2>该资源可直接使用</h2>
    <div>{task ? <Link className="btn btn-primary" to="/training/new">新建 GPU 任务</Link> :
      <Link className="btn btn-primary" to={'/workspaces/new?pool='+pool}>创建工作区</Link>}</div>
  </section>

  return <form className="desk-panel setup-form" noValidate onSubmit={event=>{event.preventDefault(); void submit()}}
    onChange={()=>setError(null)}>
    <header><h2>{task ? names[pool] + ' · ' + taskCards + ' 张' : cpu ? '申请 CPU' : '申请额外 GPU'}</h2>
      {task ? <span className="muted small">单次训练，调度到显卡后开始计时</span> :
        !cpu && base != null && <span className="muted small">基础额度 {base} 张</span>}
    </header>
    {me.home.status !== 'READY' || !me.home.quota.configured ?
      <Alert tone="warning" title="个人盘尚未就绪">可以先提交申请，启动工作区前请检查<Link to="/storage">个人磁盘</Link>。</Alert> : null}
    <fieldset disabled={busy}>
      <div className="application-pair">{selector}
        {cpu || task ? null : <div className="field">
          <label className="field-label" htmlFor="card-count">额外整卡数</label>
          <div className="card-quantity">
            <button type="button" className="btn btn-ghost" aria-label="减少一张" disabled={!validCount || cards <= 1}
              onClick={() => { setError(null); setGpu(String(cards-1)) }}><Minus /></button>
            <input id="card-count" type="number" aria-label="整卡数量" value={gpu} min={1} max={maxCards} step={1}
              aria-invalid={attempted && !validCount} onChange={event=>setGpu(event.target.value)} />
            <button type="button" className="btn btn-ghost" aria-label="增加一张" disabled={!validCount || cards >= maxCards}
              onClick={() => { setError(null); setGpu(String(cards+1)) }}><Plus /></button>
          </div>
          {inventory.data != null && <span className="muted small">最多可额外申请 {maxCards} 张</span>}
        </div>}
      </div>
      {cpu && <div className="application-pair">
        <Field label="CPU（vCPU）"><input type="number" min={0.25} max={64} step={0.25} value={vcpu}
          onChange={event=>setVcpu(event.target.value)} /></Field>
        <Field label="内存（GiB）"><input type="number" min={0.5} max={512} step={0.5} value={memory}
          onChange={event=>setMemory(event.target.value)} /></Field>
      </div>}
      <div className="field">
        <label htmlFor="request-hours" className="field-label">{task ? '运行时长（分钟）' : '时长（小时）'}</label>
        <div className="application-hours">
          <input id="request-hours" type="number" min={1} max={maxDuration} step={task ? 1 : "any"} value={duration}
            aria-invalid={attempted && !validTime} onChange={event=>setDuration(event.target.value)} />
          <div role="group" aria-label="常用时长">{(task ? [1,2,4,8] : [1,6,12,24,72]).filter(n=>n<=maxHours).map(n=>
            <button type="button" key={n} aria-pressed={+duration===(task ? n*60 : n)} onClick={()=>{setDuration(String(task ? n*60 : n)); setError(null)}}>{n} 小时</button>)}</div>
        </div>
        {task && <span className="muted small">训练结束自动释放显卡。</span>}
      </div>
      <Field label="申请用途" required hint={purpose.hint}>
        <textarea value={reason} aria-invalid={purpose.excess > 0} rows={4} placeholder={task ? '例如，训练图像分类模型' : '填写实验内容和需要这些资源的原因'}
          onChange={event=>setReason(event.target.value)} />
      </Field>
    </fieldset>
    {attempted && validation && <div role="alert" className="field-error">{validation}</div>}
    {changed ? <p className="field-error" role="alert">{changed}</p>
      : error ? <ErrorState error={error} compact /> : null}
    <footer className="application-actions">
      {validTime && (cpu || validCount) && <span aria-live="polite">
        {cpu ? formatSpec(spec) : task ? '本次训练共 ' + cards + ' 张 GPU' : '额外 ' + cards + ' 张'} · {formatDuration(Math.round(+duration * (task ? 60 : 3600)))}
      </span>}
      <Link className="btn btn-ghost" {...(workspace && !task ? workspace.link : { to: task ? '/training' : '/requests' })}>{copy.common.cancel}</Link>
      <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? labels.submitting : labels.submit}</button>
    </footer>
  </form>
}

function Receipt({record, existing, selector}: { record:AccessRequest; existing:boolean; selector:React.ReactNode }) {
  const tier = requestTierView(record)
  return <section className="desk-panel setup-form">
    {selector}
    <header><h2>{existing ? '该资源池已有待审批申请' : labels.submittedTitle}</h2><Pill tone="warning">{labels.statusPending}</Pill></header>
    <div>
      <strong>{tier ? tierLabel(tier) : formatSpec(record.spec)} · {formatDuration(record.duration_seconds)}</strong>
      <div className="muted small">{formatDateTime(record.created_at)}</div>
      {record.reason && <p className="application-purpose">{record.reason}</p>}
    </div>
    <div className="application-actions">
      <Link className="btn btn-secondary" to="/requests">我的申请</Link>
      <Link className="btn btn-primary" to={'/requests/' + record.id}>{labels.viewRequest}</Link>
    </div>
  </section>
}
