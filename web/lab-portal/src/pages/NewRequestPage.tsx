import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api'
import { formatSpec } from '../api/client'
import type { AccessRequest, CreateRequest, PoolId, ResourceSpec } from '../api/types'
import { usePortal } from '../portal/PortalProvider'
import { Alert, ErrorState, Field, PageHeader, Pill, Section } from '../components/ui'
import { formatDuration, poolLabel } from '../lib/format'
import { copy } from '../i18n/zh'
import { refreshPortalData } from '../lib/refresh'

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

function newIdempotencyKey(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `lab-${Date.now()}-${Math.random()}`
}

export function NewRequestPage() {
  const { me, api } = usePortal()
  const [search] = useSearchParams()
  const requestedPool = (search.get('pool') ?? 'cpu') as PoolId
  const pools = me?.pools ?? []
  const initialPool = pools.some((pool) => pool.id === requestedPool) ? requestedPool : 'cpu'

  const [form, setForm] = useState<FormState>({ pool: initialPool, ...DEFAULTS[initialPool], reason: '' })
  const [busy, setBusy] = useState(false)
  const [attempted, setAttempted] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [created, setCreated] = useState<AccessRequest | null>(null)
  const [replayed, setReplayed] = useState(false)
  const [idempotencyKey, setIdempotencyKey] = useState(newIdempotencyKey)

  const pool = useMemo(() => pools.find((item) => item.id === form.pool), [pools, form.pool])
  const maxHours = pool ? Math.max(1, Math.floor((pool.max_lease_seconds ?? 0) / 3600)) : 72
  const closed = pool ? !pool.open : true
  const needsApproval = Boolean(pool && me && pool.requires_approval_for.includes(me.subject.tier))
  const homeReady = Boolean(me && me.home.status === 'READY' && me.home.quota.configured)

  const update = (patch: Partial<FormState>) => setForm((current) => ({ ...current, ...patch }))

  const selectPool = (poolId: PoolId) => {
    update({ pool: poolId, ...DEFAULTS[poolId] })
  }

  const spec: ResourceSpec = {
    cpu_millicores: Math.round(Number(form.vcpu || 0) * 1000),
    memory_bytes: Math.round(Number(form.memoryGib || 0) * 1024 ** 3),
    gpu_standard: form.pool === 'gpu-standard' ? Number(form.gpu || 0) : 0,
    gpu_premium: form.pool === 'gpu-premium' ? Number(form.gpu || 0) : 0,
  }

  const validation = validate(form, spec, maxHours, closed)

  const submit = async () => {
    setAttempted(true)
    if (validation) return
    setBusy(true)
    setError(null)
    const body: CreateRequest = {
      pool: form.pool,
      spec,
      duration_seconds: Math.round(Number(form.hours) * 3600),
      reason: form.reason.trim(),
    }
    try {
      const request = await api.createRequest(body, idempotencyKey)
      setCreated(request)
      refreshPortalData()
      setReplayed(false)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 409) {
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
              <dd>{formatSpec(created.spec)}</dd>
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

          <Field label={copy.requestForm.cpu} hint={copy.requestForm.cpuHint} required>
            <input
              type="number"
              min={0.25}
              max={64}
              step={0.5}
              value={form.vcpu}
              onChange={(event) => update({ vcpu: event.target.value })}
            />
          </Field>

          <Field label={copy.requestForm.memory} hint={copy.requestForm.memoryHint} required>
            <input
              type="number"
              min={0.5}
              max={512}
              step={0.5}
              value={form.memoryGib}
              onChange={(event) => update({ memoryGib: event.target.value })}
            />
          </Field>

          <Field
            label={form.pool === 'gpu-premium' ? copy.requestForm.gpuPremium : copy.requestForm.gpuStandard}
            hint={form.pool === 'cpu' ? copy.requestForm.cpuNoGpu : copy.requestForm.gpuHint}
          >
            <input
              type="number"
              min={0}
              max={8}
              step={1}
              value={form.pool === 'cpu' ? '0' : form.gpu}
              disabled={form.pool === 'cpu'}
              onChange={(event) => update({ gpu: event.target.value })}
            />
          </Field>

          <Field label={copy.requestForm.scratch} hint={copy.requestForm.scratchHint}>
            <input type="text" value={copy.requestForm.scratchValue} disabled />
          </Field>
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
            <p className="summary-value">{formatSpec(spec)}</p>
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
  if (form.pool !== 'cpu') {
    const gpu = Number(form.gpu)
    if (!Number.isInteger(gpu) || gpu < 0 || gpu > 8) return 'GPU 数量需为 0 至 8 的整数。'
  }
  return null
}
