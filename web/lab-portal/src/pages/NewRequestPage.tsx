import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api'
import { formatSpec } from '../api/client'
import type { AccessRequest, CreateRequest, PoolId, ResourceSpec } from '../api/types'
import { usePortal } from '../portal/PortalProvider'
import { Alert, ErrorState, Field, PageHeader, Pill, Section } from '../components/ui'
import { formatBytes, formatDuration, poolLabel } from '../lib/format'
import { copy } from '../i18n/zh'
import { refreshPortalData } from '../lib/refresh'
import type { CreateRequestWithTier } from '../api/gpu'

interface FormState {
  pool: PoolId
  vcpu: string
  memoryGib: string
  gpu: string
  hours: string
  reason: string
}

const DEFAULTS: Record<PoolId, Omit<FormState, 'pool' | 'reason'>> = {
  cpu: { vcpu: '2', memoryGib: '8', gpu: '0', hours: '24' },
  'gpu-standard': { vcpu: '4', memoryGib: '16', gpu: '1', hours: '6' },
  'gpu-premium': { vcpu: '8', memoryGib: '32', gpu: '1', hours: '4' },
  system: { vcpu: '2', memoryGib: '8', gpu: '0', hours: '24' },
}

const DURATION_PRESETS = [
  { label: '1 小时', hours: 1 },
  { label: '6 小时', hours: 6 },
  { label: '12 小时', hours: 12 },
  { label: '24 小时', hours: 24 },
  { label: '72 小时', hours: 72 },
]

function requestSummary(pool: PoolId, spec: ResourceSpec, count = 1): string {
  if (pool === 'cpu') return formatSpec(spec)
  return `${pool === 'gpu-premium' ? '高级' : '标准'} GPU · ${count} 张整卡`
}

function newIdempotencyKey(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `lab-${Date.now()}-${Math.random()}`
}

export function NewRequestPage() {
  const { me, api } = usePortal()
  const [search] = useSearchParams()
  const navigate = useNavigate()
  const poolParam = search.get('pool')
  const requestedPool = (poolParam ?? 'cpu') as PoolId
  const pools = me?.pools ?? []
  const initialPool = pools.some((pool) => pool.id === requestedPool) ? requestedPool : 'cpu'
  const selectingPool = !poolParam || !pools.some((pool) => pool.id === poolParam)

  const [form, setForm] = useState<FormState>({ pool: initialPool, ...DEFAULTS[initialPool], reason: '' })
  const [busy, setBusy] = useState(false)
  const [attempted, setAttempted] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [created, setCreated] = useState<AccessRequest | null>(null)
  const [replayed, setReplayed] = useState(false)
  const [idempotencyKey, setIdempotencyKey] = useState(newIdempotencyKey)
  const [directNotice, setDirectNotice] = useState(false)

  const pool = useMemo(() => pools.find((item) => item.id === form.pool), [pools, form.pool])
  const maxHours = pool ? Math.max(1, Math.floor((pool.max_lease_seconds ?? 0) / 3600)) : 72
  const closed = pool ? !pool.open : true
  const needsApproval = Boolean(pool && me && pool.requires_approval_for.includes(me.subject.tier))
  const homeReady = Boolean(me && me.home.status === 'READY' && me.home.quota.configured)
  const cpuOccupiedKnown = me?.usage?.usage?.cpu_millicores != null && me?.usage?.reserved?.cpu_millicores != null
  const memOccupiedKnown = me?.usage?.usage?.memory_bytes != null && me?.usage?.reserved?.memory_bytes != null

  const update = (patch: Partial<FormState>) => setForm((current) => ({ ...current, ...patch }))

  const selectPool = (poolId: PoolId) => {
    update({ pool: poolId, ...DEFAULTS[poolId] })
  }

  const spec: ResourceSpec = form.pool === 'cpu'
    ? {
        cpu_millicores: Math.round(Number(form.vcpu || 0) * 1000),
        memory_bytes: Math.round(Number(form.memoryGib || 0) * 1024 ** 3),
        gpu_standard: 0,
        gpu_premium: 0,
      }
    : { cpu_millicores: 1000, memory_bytes: 2 * 1024 ** 3, gpu_standard: 0, gpu_premium: 0 }

  const validation = validate(form, spec, maxHours, closed)

  const submit = async () => {
    setAttempted(true)
    setDirectNotice(false)
    if (validation) return
    if (selectingPool) {
    const standard = pools.find((item) => item.id === 'gpu-standard')
    const premium = pools.find((item) => item.id === 'gpu-premium')
    return (
      <>
        <PageHeader title={copy.requestForm.title} description="选择工作区类型：CPU 在额度内直接创建；GPU 先按等级申请授权，再选择型号和兼容环境创建。" />
        {me ? (
          <Section title="账号资源占用" description="CPU/内存剩余来自当前账本；GPU 授权不增加 CPU/内存额度。">
            <dl className="definitions definitions-wide">
              <div className="definition"><dt>CPU 可用</dt><dd>{me.usage.effective?.cpu_millicores != null ? `${((me.usage.effective.cpu_millicores ?? 0) / 1000).toFixed(2)} vCPU` : "未知"}</dd></div>
              <div className="definition"><dt>内存可用</dt><dd>{me.usage.effective?.memory_bytes != null ? formatBytes(me.usage.effective.memory_bytes ?? 0) : "未知"}</dd></div>
            </dl>
          </Section>
        ) : null}
        <Section title="选择工作区类型" description="三档入口；高级 GPU 当前无登记硬件时暂不可用。">
          <label className="field"><span className="field-label">工作区类型</span><select defaultValue="" onChange={(event) => { const value = event.target.value; if (value === 'cpu') window.location.assign('/templates'); else if (value) navigate(`/requests/new?pool=${encodeURIComponent(value)}`); }}><option value="">选择类型</option><option value="cpu">CPU 工作区</option><option value="gpu-standard">标准 GPU</option><option value="gpu-premium" disabled={!premium?.open}>高级 GPU</option></select></label>
          <div className="pool-grid">
            <article className="pool-card"><h3>CPU 工作区</h3><p className="muted small">额度内直接创建，无需审批。</p><a className="btn btn-primary" href="/templates">创建工作区</a></article>
            <article className="pool-card"><h3>申请标准 GPU</h3><p className="muted small">按等级、整卡数 1、时长申请；批准后再选型号和环境。</p>{standard?.open ? <Link className="btn btn-primary" to="/requests/new?pool=gpu-standard">填写 GPU 申请</Link> : <button className="btn" disabled>暂未开放</button>}</article>
            <article className="pool-card"><h3>高级 GPU</h3><p className="muted small">当前无已登记可调度设备。</p>{premium?.open ? <Link className="btn btn-primary" to="/requests/new?pool=gpu-premium">填写 GPU 申请</Link> : <button className="btn" disabled>暂未开放</button>}</article>
          </div>
        </Section>
      </>
    )
  }

  if (form.pool === 'cpu' && pool?.open && !needsApproval) {
      setDirectNotice(true)
      return
    }
    setBusy(true)
    setError(null)
    const gpuTier = form.pool === 'gpu-premium' ? 'premium' : form.pool === 'gpu-standard' ? 'standard' : undefined
    const body = (gpuTier
      ? { pool: form.pool, gpu_tier: gpuTier, gpu_count: Math.max(1, Math.min(2, Number(form.gpu) || 1)), duration_seconds: Math.round(Number(form.hours) * 3600), reason: form.reason.trim() }
      : { pool: form.pool, spec, duration_seconds: Math.round(Number(form.hours) * 3600), reason: form.reason.trim() }) as CreateRequestWithTier
    try {
      const request = await api.createRequest(body as CreateRequest, idempotencyKey)
      setCreated(request)
      refreshPortalData()
      setReplayed(false)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 409) {
        const details = (reason.details ?? (reason.body as { details?: Record<string, unknown> } | null)?.details) as { reason?: string } | undefined
        if (details?.reason === 'approval_not_required') {
          setDirectNotice(true)
          return
        }
        const existing = reason.body as AccessRequest | null
        if (existing && typeof existing === 'object' && 'id' in existing && 'status' in existing) {
          setCreated(existing)
          setReplayed(true)
        } else {
          setError(reason)
        }
      } else {
        setError(reason)
      }
    } finally {
      setBusy(false)
    }
  }

  if (selectingPool) {
    const standard = pools.find((item) => item.id === 'gpu-standard')
    const premium = pools.find((item) => item.id === 'gpu-premium')
    return (
      <>
        <PageHeader title={copy.requestForm.title} description="选择工作区类型：CPU 在额度内直接创建；GPU 先按等级申请授权，再选择型号和兼容环境创建。" />
        {me ? (
          <Section title="账号资源占用" description="CPU/内存剩余来自当前账本；GPU 授权不增加 CPU/内存额度。">
            <dl className="definitions definitions-wide">
              <div className="definition"><dt>CPU 可用</dt><dd>{me.usage.effective?.cpu_millicores != null ? `${((me.usage.effective.cpu_millicores ?? 0) / 1000).toFixed(2)} vCPU` : "未知"}</dd></div>
              <div className="definition"><dt>内存可用</dt><dd>{me.usage.effective?.memory_bytes != null ? formatBytes(me.usage.effective.memory_bytes ?? 0) : "未知"}</dd></div>
            </dl>
          </Section>
        ) : null}
        <Section title="选择工作区类型" description="三档入口；高级 GPU 当前无登记硬件时暂不可用。">
          <label className="field"><span className="field-label">工作区类型</span><select defaultValue="" onChange={(event) => { const value = event.target.value; if (value === 'cpu') window.location.assign('/templates'); else if (value) navigate(`/requests/new?pool=${encodeURIComponent(value)}`); }}><option value="">选择类型</option><option value="cpu">CPU 工作区</option><option value="gpu-standard">标准 GPU</option><option value="gpu-premium" disabled={!premium?.open}>高级 GPU</option></select></label>
          <div className="pool-grid">
            <article className="pool-card"><h3>CPU 工作区</h3><p className="muted small">额度内直接创建，无需审批。</p><a className="btn btn-primary" href="/templates">创建工作区</a></article>
            <article className="pool-card"><h3>申请标准 GPU</h3><p className="muted small">按等级、整卡数 1、时长申请；批准后再选型号和环境。</p>{standard?.open ? <Link className="btn btn-primary" to="/requests/new?pool=gpu-standard">填写 GPU 申请</Link> : <button className="btn" disabled>暂未开放</button>}</article>
            <article className="pool-card"><h3>高级 GPU</h3><p className="muted small">当前无已登记可调度设备。</p>{premium?.open ? <Link className="btn btn-primary" to="/requests/new?pool=gpu-premium">填写 GPU 申请</Link> : <button className="btn" disabled>暂未开放</button>}</article>
          </div>
        </Section>
      </>
    )
  }

  if (form.pool === 'cpu' && pool?.open && !needsApproval) {
    return (
      <>
        <PageHeader
          title={copy.requestForm.title}
          description="CPU 池当前等级可直接使用，无需提交开通审批。"
          actions={<Link className="btn btn-ghost" to="/workspaces">前往工作区</Link>}
        />
        {me ? (
          <Section title="账号资源占用" description="总量、已占与剩余来自当前账本；停止其它工作区只释放占用，不会提高总额度。">
            <dl className="definitions definitions-wide">
              <div className="definition"><dt>CPU 总预算</dt><dd>{(me.usage.limits?.cpu_millicores ?? null) === null ? "未知" : `${((me.usage.limits?.cpu_millicores ?? 0) / 1000).toFixed(2)} vCPU`}</dd></div>
              <div className="definition"><dt>CPU 已占</dt><dd>{cpuOccupiedKnown ? `${(((me.usage.usage?.cpu_millicores ?? 0) + (me.usage.reserved?.cpu_millicores ?? 0)) / 1000).toFixed(2)} vCPU` : "未知"}</dd></div>
              <div className="definition"><dt>CPU 可用</dt><dd>{(me.usage.effective?.cpu_millicores ?? null) === null ? "未知" : `${((me.usage.effective?.cpu_millicores ?? 0) / 1000).toFixed(2)} vCPU`}</dd></div>
              <div className="definition"><dt>内存总预算</dt><dd>{(me.usage.limits?.memory_bytes ?? null) === null ? "未知" : formatBytes(me.usage.limits?.memory_bytes ?? 0)}</dd></div>
              <div className="definition"><dt>内存已占</dt><dd>{memOccupiedKnown ? formatBytes((me.usage.usage?.memory_bytes ?? 0) + (me.usage.reserved?.memory_bytes ?? 0)) : "未知"}</dd></div>
              <div className="definition"><dt>内存可用</dt><dd>{(me.usage.effective?.memory_bytes ?? null) === null ? "未知" : formatBytes(me.usage.effective?.memory_bytes ?? 0)}</dd></div>
            </dl>
          </Section>
        ) : null}
        <Alert tone="info" title="CPU 池无需审批">
          直接前往工作区创建即可。已占满时停止其它工作区只释放占用；所需规格超过总预算需联系管理员提额，门户不会自动增加预算。
          <Link className="btn btn-small btn-primary" to="/workspaces">前往工作区</Link>
        </Alert>
      </>
    )
  }

  if (created) {
    return (
      <>
        <PageHeader title={copy.requestForm.submittedTitle} description={copy.requestForm.submittedDesc} />
        <Alert tone={replayed ? 'info' : 'success'} title={replayed ? copy.requestForm.replayTitle : copy.requestForm.receivedTitle}>
          {replayed ? copy.requestForm.replayBody : copy.requestForm.receivedBody}
        </Alert>
        <Section title={`申请 ${created.id.slice(0, 8)}…`}>
          <dl className="definitions">
            <div className="definition">
              <dt>{copy.requestForm.pool}</dt>
              <dd>{poolLabel(created.pool)}</dd>
            </div>
            <div className="definition">
              <dt>{copy.requestForm.summaryLabel}</dt>
              <dd>{requestSummary(created.pool ?? 'cpu', created.spec, (created.spec.gpu_standard ?? 0) + (created.spec.gpu_premium ?? 0) || 1)}</dd>
            </div>
            <div className="definition">
              <dt>{copy.requestForm.duration}</dt>
              <dd>{formatDuration(created.duration_seconds)}</dd>
            </div>
            <div className="definition">
              <dt>{copy.requests.colStatus}</dt>
              <dd>
                <Pill tone="warning">{copy.requestForm.statusPending}</Pill>
              </dd>
            </div>
          </dl>
          <div className="form-actions">
            <Link className="btn btn-primary" to={`/requests/${created.id}`}>
              {copy.requestForm.viewRequest}
            </Link>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                setCreated(null)
                setReplayed(false)
                setAttempted(false)
                setIdempotencyKey(newIdempotencyKey())
                update({ reason: '' })
              }}
            >
              {copy.requestForm.submitAnother}
            </button>
            <a className="btn btn-ghost" href="/workspaces">
              {copy.requestForm.openCoder}
            </a>
          </div>
        </Section>
      </>
    )
  }

  return (
    <>
      <PageHeader
        title={copy.requestForm.title}
        description={copy.requestForm.subtitle}
        actions={
          <Link className="btn btn-ghost" to="/requests">
            {copy.common.backToRequests}
          </Link>
        }
      />

      {!homeReady ? (
        <Alert tone="warning" title={copy.requestForm.homeWarnTitle}>
          {copy.requestForm.homeWarnBody}
        </Alert>
      ) : null}

      {form.pool === 'cpu' && me && me.usage ? (
        <Section title="账号资源占用" description="总量、已占与剩余来自当前账本；停止其它工作区只释放占用，不会提高总额度。">
          <dl className="definitions definitions-wide">
            <div className="definition"><dt>CPU 总预算</dt><dd>{(me.usage.limits?.cpu_millicores ?? null) === null ? "未配置" : `${((me.usage.limits?.cpu_millicores ?? 0) / 1000).toFixed(2)} vCPU`}</dd></div>
            <div className="definition"><dt>CPU 已占</dt><dd>{cpuOccupiedKnown ? `${(((me.usage.usage?.cpu_millicores ?? 0) + (me.usage.reserved?.cpu_millicores ?? 0)) / 1000).toFixed(2)} vCPU` : "未知"}</dd></div>
            <div className="definition"><dt>CPU 可用</dt><dd>{(me.usage.effective?.cpu_millicores ?? null) === null ? "未知" : `${((me.usage.effective?.cpu_millicores ?? 0) / 1000).toFixed(2)} vCPU`}</dd></div>
            <div className="definition"><dt>内存总预算</dt><dd>{(me.usage.limits?.memory_bytes ?? null) === null ? "未配置" : formatBytes(me.usage.limits?.memory_bytes)}</dd></div>
            <div className="definition"><dt>内存已占</dt><dd>{memOccupiedKnown ? formatBytes((me.usage.usage?.memory_bytes ?? 0) + (me.usage.reserved?.memory_bytes ?? 0)) : "未知"}</dd></div>
            <div className="definition"><dt>内存可用</dt><dd>{(me.usage.effective?.memory_bytes ?? null) === null ? "未知" : formatBytes(me.usage.effective?.memory_bytes)}</dd></div>
          </dl>
          <p className="quota-footnote">申请规格超过总预算时，需联系管理员提额；停止工作区只释放当前占用。</p>
        </Section>
      ) : null}

      {directNotice ? (
        <Alert tone="info" title="CPU 池无需审批">
          当前等级可直接使用 CPU 池，不需要提交开通审批；请前往工作区按总预算创建。若所需规格超过总预算，请联系管理员提高额度；停止其它工作区只能释放占用。
          <Link className="btn btn-small btn-primary" to="/workspaces">前往工作区</Link>
        </Alert>
      ) : null}

      <Section title={copy.requestForm.sectionTitle} description={copy.requestForm.sectionDesc}>
        <div className="form-grid">
          <Field label={copy.requestForm.pool} required>
            <select value={form.pool} onChange={(event) => selectPool(event.target.value as PoolId)}>
              {pools.map((item) => (
                <option key={item.id} value={item.id} disabled={!item.open}>
                  {poolLabel(item.id)}
                  {item.open ? '' : ` — ${item.closed_reason ?? '未开放'}`}
                </option>
              ))}
            </select>
          </Field>

          <Field label={copy.requestForm.duration} hint={copy.requestForm.durationHint(maxHours)} required>
            <div className="duration-row">
              <input
                type="number"
                min={1}
                max={maxHours}
                step={1}
                value={form.hours}
                onChange={(event) => update({ hours: event.target.value })}
                aria-label="申请时长（小时）"
              />
              <span className="muted">{copy.common.hours}</span>
            </div>
            <div className="chip-row">
              {DURATION_PRESETS.filter((preset) => preset.hours <= maxHours).map((preset) => (
                <button
                  key={preset.hours}
                  type="button"
                  className={`chip${Number(form.hours) === preset.hours ? ' chip-active' : ''}`}
                  onClick={() => update({ hours: String(preset.hours) })}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </Field>

          {form.pool !== 'cpu' ? (
            <Field label="整卡数量" hint="1–2 张；同等级授权上限由管理员审批。">
              <input type="number" min={1} max={2} step={1} value={form.gpu} onChange={(event) => update({ gpu: event.target.value })} aria-label="整卡数量" />
            </Field>
          ) : null}
          {form.pool === 'cpu' ? (
            <>
              <Field label={copy.requestForm.cpu} hint={copy.requestForm.cpuHint} required>
                <input type="number" min={0.25} max={64} step={0.5} value={form.vcpu} onChange={(event) => update({ vcpu: event.target.value })} />
              </Field>
              <Field label={copy.requestForm.memory} hint={copy.requestForm.memoryHint} required>
                <input type="number" min={0.5} max={512} step={0.5} value={form.memoryGib} onChange={(event) => update({ memoryGib: event.target.value })} />
              </Field>
            </>
          ) : (
            <Alert tone="info" title="按 GPU 等级申请">
              首版一次一张，无需选择型号/vCPU/内存；型号与兼容环境在获授权后的创建工作区页选择，CPU/内存从账号现有额度分配。
            </Alert>
          )}

        </div>

        <Field label={copy.requestForm.reason} hint={copy.requestForm.reasonHint} required>
          <textarea
            rows={4}
            maxLength={2000}
            value={form.reason}
            onChange={(event) => update({ reason: event.target.value })}
            placeholder={copy.requestForm.reasonPlaceholder}
          />
        </Field>

        <div className="request-summary">
          <div>
            <span className="muted small">{copy.requestForm.summaryLabel}</span>
            <p className="summary-value">{requestSummary(form.pool, spec, Number(form.gpu) || 1)}</p>
            <p className="muted small">
              {poolLabel(form.pool)} · {form.hours || '0'} 小时
              {needsApproval ? ` · ${copy.requestForm.approvalNeeded}` : ` · ${copy.requestForm.direct}`}
              {closed ? ` · ${copy.requestForm.poolClosed}` : ''}
            </p>
          </div>
        </div>

        {closed && pool ? (
          <Alert tone="warning" title="该资源池未开放">
            {pool.closed_reason ?? '当前不可提交该资源池的申请。'}
          </Alert>
        ) : null}
        {attempted && validation ? <Alert tone="info" title={copy.requestForm.checkForm}>{validation}</Alert> : null}
        {error ? <ErrorState error={error} compact /> : null}

        <div className="form-actions">
          <button type="button" className="btn btn-primary" onClick={submit} disabled={busy || closed}>
            {busy ? copy.requestForm.submitting : copy.requestForm.submit}
          </button>
          <Link className="btn btn-ghost" to="/requests">
            {copy.common.cancel}
          </Link>
          <span className="muted small">{copy.requestForm.duplicateNote}</span>
        </div>
      </Section>
    </>
  )
}

function validate(form: FormState, spec: ResourceSpec, maxHours: number, closed: boolean): string | null {
  if (closed) return '请选择已开放的资源池。'
  if (!form.reason.trim()) return '请填写申请用途。'
  if (form.reason.length > 2000) return '用途不能超过 2000 个字符。'
  if (!Number.isFinite(spec.cpu_millicores) || spec.cpu_millicores < 250 || spec.cpu_millicores > 64000) {
    return 'CPU 需在 0.25 至 64 vCPU 之间。'
  }
  if (!Number.isFinite(spec.memory_bytes) || spec.memory_bytes < 512 * 1024 ** 2 || spec.memory_bytes > 512 * 1024 ** 3) {
    return '内存需在 0.5 至 512 GiB 之间。'
  }
  const hours = Number(form.hours)
  if (!Number.isFinite(hours) || hours < 1 || hours > maxHours) return `时长需在 1 至 ${maxHours} 小时之间。`
  // GPU 按等级申请：不在申请表选型号/卡数；创建页再选型号与环境。
  return null
}
