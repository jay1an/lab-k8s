import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api'
import { formatSpec } from '../api/client'
import type { AccessRequest, CreateRequest, PoolId, ResourceSpec } from '../api/types'
import { usePortal } from '../portal/PortalProvider'
import { Alert, ErrorState, Field, PageHeader, Section, Pill } from '../components/ui'
import { formatDuration, poolLabel } from '../lib/format'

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
  { label: '1 h', hours: 1 },
  { label: '6 h', hours: 6 },
  { label: '12 h', hours: 12 },
  { label: '24 h', hours: 24 },
  { label: '72 h', hours: 72 },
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
        <PageHeader title="Request submitted" description="The backend is the source of truth for status; refresh to see the latest decision." />
        <Alert tone={replayed ? 'info' : 'success'} title={replayed ? 'An equivalent pending request already exists' : 'Request received'}>
          {replayed
            ? 'The backend matched this submission to your existing pending request and did not create a duplicate.'
            : 'Your request is pending review. You can withdraw it while it is pending.'}
        </Alert>
        <Section title={`Request ${created.id.slice(0, 8)}…`}>
          <dl className="definitions">
            <div className="definition">
              <dt>Pool</dt>
              <dd>{poolLabel(created.pool)}</dd>
            </div>
            <div className="definition">
              <dt>Specification</dt>
              <dd>{formatSpec(created.spec)}</dd>
            </div>
            <div className="definition">
              <dt>Duration</dt>
              <dd>{formatDuration(created.duration_seconds)}</dd>
            </div>
            <div className="definition">
              <dt>Status</dt>
              <dd>
                <Pill tone="warning">Pending approval</Pill>
              </dd>
            </div>
          </dl>
          <div className="form-actions">
            <Link className="btn btn-primary" to={`/requests/${created.id}`}>
              View request
            </Link>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                setCreated(null)
                setReplayed(false)
                setIdempotencyKey(newIdempotencyKey())
                update({ reason: '' })
              }}
            >
              Submit another
            </button>
            <a className="btn btn-ghost" href="/workspaces">
              Open Coder Workspaces
            </a>
          </div>
        </Section>
      </>
    )
  }

  return (
    <>
      <PageHeader
        title="New request"
        description="Ask for GPU access, more CPU/RAM than your tier, or a longer lease. Premium GPU hardware is not available in this pilot."
        actions={
          <Link className="btn btn-ghost" to="/requests">
            Back to requests
          </Link>
        }
      />

      {!homeReady ? (
        <Alert tone="warning" title="Home is not ready">
          You can submit a request, but a workspace cannot start until Persistent Home is provisioned. Approvals do not
          bypass the Home check.
        </Alert>
      ) : null}

      <Section title="Request details" description="Limits come from the backend; this form only shapes the request.">
        <div className="form-grid">
          <Field label="Resource pool" required>
            <select value={form.pool} onChange={(event) => selectPool(event.target.value as PoolId)}>
              {pools.map((item) => (
                <option key={item.id} value={item.id} disabled={!item.open}>
                  {poolLabel(item.id)}
                  {item.open ? '' : ` — ${item.closed_reason ?? 'not open'}`}
                </option>
              ))}
            </select>
          </Field>

          <Field label="Duration" hint={`Between 1 and ${maxHours} hours for this pool.`} required>
            <div className="duration-row">
              <input
                type="number"
                min={1}
                max={maxHours}
                step={1}
                value={form.hours}
                onChange={(event) => update({ hours: event.target.value })}
                aria-label="Duration in hours"
              />
              <span className="muted">hours</span>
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

          <Field label="CPU" hint="vCPU, fractional values allowed (0.5 step)." required>
            <input
              type="number"
              min={0.25}
              max={64}
              step={0.5}
              value={form.vcpu}
              onChange={(event) => update({ vcpu: event.target.value })}
            />
          </Field>

          <Field label="Memory" hint="GiB of RAM." required>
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
            label={form.pool === 'gpu-premium' ? 'Premium GPUs' : 'Standard GPUs'}
            hint={form.pool === 'cpu' ? 'CPU requests do not include a GPU.' : 'Whole GPUs only; no time-slicing.'}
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

          <Field label="Scratch storage" hint="Temporary per-workspace disk on the compute node. The pilot has not enabled Scratch supply, so it is not requestable here.">
            <input type="text" value="Not enabled in this pilot" disabled />
          </Field>
        </div>

        <Field label="Purpose" hint="Shown to the reviewer. Do not include secrets or private data." required>
          <textarea
            rows={4}
            maxLength={2000}
            value={form.reason}
            onChange={(event) => update({ reason: event.target.value })}
            placeholder="What will you run, and why does it need this pool or lease length?"
          />
        </Field>

        <div className="request-summary">
          <div>
            <span className="muted small">Normalised specification</span>
            <p className="summary-value">{formatSpec(spec)}</p>
            <p className="muted small">
              {poolLabel(form.pool)} · {form.hours || '0'} h
              {needsApproval ? ' · approval required for your tier' : ' · direct access for your tier'}
              {closed ? ' · pool not open' : ''}
            </p>
          </div>
        </div>

        {closed && pool ? <Alert tone="warning" title="This pool is not open">{pool.closed_reason ?? 'Submissions are disabled for this pool.'}</Alert> : null}
        {attempted && validation ? <Alert tone="info" title="Check the form">{validation}</Alert> : null}
        {error ? <ErrorState error={error} compact /> : null}

        <div className="form-actions">
          <button type="button" className="btn btn-primary" onClick={submit} disabled={busy || closed}>
            {busy ? 'Submitting…' : 'Submit request'}
          </button>
          <Link className="btn btn-ghost" to="/requests">
            Cancel
          </Link>
          <span className="muted small">
            Repeated clicks reuse one idempotency key; the server decides whether a new request is created.
          </span>
        </div>
      </Section>
    </>
  )
}

function validate(form: FormState, spec: ResourceSpec, maxHours: number, closed: boolean): string | null {
  if (closed) return 'Select an open pool.'
  if (!form.reason.trim()) return 'Describe the purpose of the request.'
  if (form.reason.length > 2000) return 'Keep the purpose under 2000 characters.'
  if (!Number.isFinite(spec.cpu_millicores) || spec.cpu_millicores < 250 || spec.cpu_millicores > 64000) {
    return 'CPU must be between 0.25 and 64 vCPU.'
  }
  if (!Number.isFinite(spec.memory_bytes) || spec.memory_bytes < 512 * 1024 ** 2 || spec.memory_bytes > 512 * 1024 ** 3) {
    return 'Memory must be between 0.5 and 512 GiB.'
  }
  const hours = Number(form.hours)
  if (!Number.isFinite(hours) || hours < 1 || hours > maxHours) return `Duration must be between 1 and ${maxHours} hours.`
  if (form.pool !== 'cpu') {
    const gpu = Number(form.gpu)
    if (!Number.isInteger(gpu) || gpu < 0 || gpu > 8) return 'GPU count must be a whole number between 0 and 8.'
  }
  return null
}
