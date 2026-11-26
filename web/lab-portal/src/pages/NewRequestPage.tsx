import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api'
import { formatSpec } from '../api/client'
import type { AccessRequest, CreateRequest, PoolId, ResourceSpec } from '../api/types'
import { usePortal } from '../portal/PortalProvider'
import { Alert, ErrorState, Field, PageHeader, Pill, Section } from '../components/ui'
import { formatBytes, formatDuration, poolLabel } from '../lib/format'
import { copy } from '../i18n/zh'
import { refreshPortalData } from '../lib/refresh'
import { useAsync } from '../hooks/useAsync'
import { r15Client } from '../api/r15-adapter'
import type { CreateRequestWithGPU } from '../api/gpu'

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
  const [gpuTypeId, setGpuTypeId] = useState('')
  const [directNotice, setDirectNotice] = useState(false)
  const gpuTypes = useAsync(() => r15Client(api).listGPUTypes(), [api])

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

  const gpuTier = form.pool === 'gpu-premium' ? 'premium' : 'standard'
  const eligibleTypes = (gpuTypes.data?.items ?? []).filter((type) => type.tier === gpuTier)
  const selectedType = eligibleTypes.find((type) => type.type_id === gpuTypeId) ?? null
  const gpuSelection = form.pool !== 'cpu' && selectedType && Number(form.gpu) > 0
    ? { type_id: selectedType.type_id, count: Number(form.gpu) }
    : undefined
  const spec: ResourceSpec = {
    cpu_millicores: Math.round(Number(form.vcpu || 0) * 1000),
    memory_bytes: Math.round(Number(form.memoryGib || 0) * 1024 ** 3),
    // 型号选择与 spec 数量只保留一个来源，避免 gpu 与 spec 计数冲突。
    gpu_standard: !gpuSelection && form.pool === 'gpu-standard' ? Number(form.gpu || 0) : 0,
    gpu_premium: !gpuSelection && form.pool === 'gpu-premium' ? Number(form.gpu || 0) : 0,
  }

  const validation = validate(form, spec, maxHours, closed, selectedType)

  const submit = async () => {
    setAttempted(true)
    setDirectNotice(false)
    if (validation) return
    if (form.pool === 'cpu' && pool?.open && !needsApproval) {
      setDirectNotice(true)
      return
    }
    setBusy(true)
    setError(null)
    const body: CreateRequestWithGPU = {
      pool: form.pool,
      spec,
      duration_seconds: Math.round(Number(form.hours) * 3600),
      reason: form.reason.trim(),
      ...(gpuSelection ? { gpu: gpuSelection } : {}),
    }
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

      {me && me.usage ? (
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

          {form.pool !== 'cpu' ? (
            <Field label="GPU 型号" hint="standard/premium 只是资源池标签；必须选择具体型号与整卡数。" required>
              <select value={gpuTypeId} onChange={(event) => setGpuTypeId(event.target.value)}>
                <option value="">{gpuTypes.loading ? '读取型号目录…' : '选择型号'}</option>
                {eligibleTypes.map((type) => {
                  const unavailable = !type.schedulable || !type.capacity_known || !type.whole_card || type.mixed_card_node || type.available === null || type.available <= 0
                  return (
                    <option key={type.type_id} value={type.type_id} disabled={unavailable}>
                      {type.product_name} · {type.whole_card ? '整卡' : '非整卡'} · {type.capacity_known && type.available !== null ? `可用 ${type.available}/${type.total ?? '—'}` : '容量未知'} · {type.schedulable ? '可调度' : '不可调度'}{type.mixed_card_node ? ' · 混卡不支持' : ''}
                    </option>
                  )
                })}
              </select>
              {gpuTypes.error ? <span className="field-error">型号目录不可用，暂不能提交 GPU 申请。</span> : null}
              {selectedType ? (
                <span className="muted small">
                  {selectedType.product_name}（{selectedType.type_id}） · 显存{' '}
                  {selectedType.visible_memory_bytes ? `可见 ${formatBytes(selectedType.visible_memory_bytes)}` : selectedType.nominal_memory_bytes ? `标称 ${formatBytes(selectedType.nominal_memory_bytes)}` : '未提供'}
                  {selectedType.mixed_card_node ? ' · 混卡节点不支持精确整卡分配' : ''}
                </span>
              ) : null}
            </Field>
          ) : null}
          {form.pool !== 'cpu' ? (
            <Field label="整卡数量" hint={selectedType?.capacity_known && selectedType.available !== null ? `当前目录可用 ${selectedType.available} 张；申请 201 不等于占卡。` : '容量未知时不能申请。'} required>
              <input type="number" min={1} max={selectedType?.available ?? 8} step={1} value={form.gpu} onChange={(event) => update({ gpu: event.target.value })} />
            </Field>
          ) : null}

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

function validate(form: FormState, spec: ResourceSpec, maxHours: number, closed: boolean, selectedType: import('../api/environments').GPUType | null): string | null {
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
    if (!selectedType) return '请选择具体 GPU 型号。'
    if (!selectedType.schedulable || !selectedType.capacity_known || !selectedType.whole_card) return '该 GPU 型号当前不可调度或容量未知，不能申请。'
    if (selectedType.mixed_card_node) return '该型号位于混卡节点，暂不支持精确整卡分配，不能申请。'
    const gpu = Number(form.gpu)
    if (!Number.isInteger(gpu) || gpu < 1) return '整卡数量需为正整数。'
    if (selectedType.available === null || gpu > selectedType.available) return '整卡数量超过目录可用容量；容量未知不代表空闲。'
  }
  return null
}
