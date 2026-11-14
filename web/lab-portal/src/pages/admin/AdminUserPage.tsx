import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { HomeCard } from '../../components/HomeCard'
import { CopyButton } from '../../components/CopyButton'
import { Alert, ErrorState, Field, PageHeader, Section, Skeleton } from '../../components/ui'
import { formatCpu, formatBytes, tierLabel } from '../../lib/format'
import type { AdminUser, Budget, Tier } from '../../api/types'

export function AdminUserPage() {
  const { userId } = useParams<{ userId: string }>()
  const { api } = usePortal()
  const state = useAsync(() => api.adminGetUser(userId ?? ''), [api, userId])

  return (
    <>
      <PageHeader
        title="Manage member"
        description="Adjust the tier, account status and entitlement caps. Every change is audited."
        actions={
          <Link className="btn btn-ghost" to="/admin/users">
            Back to users
          </Link>
        }
      />

      {state.loading ? <Skeleton lines={6} /> : null}
      {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}

      {state.data ? (
        <>
          <section className="identity-strip">
            <div className="identity-main">
              <span className="avatar avatar-large" aria-hidden="true">
                {(state.data.subject.display_name ?? state.data.subject.username).slice(0, 1).toUpperCase()}
              </span>
              <div>
                <h2 className="identity-name">{state.data.subject.display_name ?? state.data.subject.username}</h2>
                <p className="muted">
                  @{state.data.subject.username} · {tierLabel(state.data.subject.tier)}
                </p>
              </div>
            </div>
          </section>

          <details className="identity-details">
            <summary>Account details</summary>
            <div className="identity-details-body">
              <span className="muted small">Stable account ID</span>
              <code className="mono identity-uuid">{state.data.subject.coder_user_id}</code>
              <CopyButton value={state.data.subject.coder_user_id} />
            </div>
          </details>

          <UserEditor user={state.data} onSaved={state.reload} />

          <Section title="Current consumption" description="What this member is using right now.">
            <dl className="definitions definitions-wide">
              <div className="definition">
                <dt>CPU used</dt>
                <dd>{formatCpu(state.data.usage.cpu_millicores)}</dd>
              </div>
              <div className="definition">
                <dt>Memory used</dt>
                <dd>{formatBytes(state.data.usage.memory_bytes)}</dd>
              </div>
              <div className="definition">
                <dt>Standard GPUs used</dt>
                <dd>{state.data.usage.gpu_standard ?? 'Unavailable'}</dd>
              </div>
              <div className="definition">
                <dt>Workspaces</dt>
                <dd>{state.data.usage.workspaces ?? 'Unavailable'}</dd>
              </div>
            </dl>
          </Section>

          <HomeSection user={state.data} onChanged={state.reload} />
        </>
      ) : null}
    </>
  )
}

function toGib(bytes: number | null): string {
  return bytes === null ? '' : String(Math.round((bytes / 1024 ** 3) * 10) / 10)
}

function fromGib(value: string): number | null {
  if (value.trim() === '') return null
  const gib = Number(value)
  if (!Number.isFinite(gib) || gib < 0) return null
  return Math.round(gib * 1024 ** 3)
}

function numOrNull(value: string): number | null {
  if (value.trim() === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) && parsed >= 0 ? Math.round(parsed) : null
}

function UserEditor({ user, onSaved }: { user: AdminUser; onSaved: () => void }) {
  const { api } = usePortal()
  const [tier, setTier] = useState<Tier>(user.subject.tier)
  const [status, setStatus] = useState(user.subject.status)
  const [cpu, setCpu] = useState(user.limits.cpu_millicores === null ? '' : String((user.limits.cpu_millicores ?? 0) / 1000))
  const [memory, setMemory] = useState(toGib(user.limits.memory_bytes ?? null))
  const [gpuStandard, setGpuStandard] = useState(user.limits.gpu_standard === null ? '' : String(user.limits.gpu_standard ?? 0))
  const [gpuPremium, setGpuPremium] = useState(user.limits.gpu_premium === null ? '' : String(user.limits.gpu_premium ?? 0))
  const [workspaces, setWorkspaces] = useState(user.limits.max_workspaces === null ? '' : String(user.limits.max_workspaces ?? 0))
  const [home, setHome] = useState(toGib(user.limits.home_bytes ?? null))
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [saved, setSaved] = useState(false)

  const save = async () => {
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      if (!reason.trim()) throw new Error('Describe why this entitlement is changing.')
      const limits: Budget = {
        cpu_millicores: cpu.trim() === '' ? null : Math.round(Number(cpu) * 1000),
        memory_bytes: fromGib(memory),
        gpu_standard: numOrNull(gpuStandard),
        gpu_premium: numOrNull(gpuPremium),
        max_workspaces: numOrNull(workspaces),
        home_bytes: fromGib(home),
        scratch_bytes: user.limits.scratch_bytes ?? null,
      }
      await api.adminUpdateUser(user.subject.coder_user_id, { tier, status, limits, reason: reason.trim() }, crypto.randomUUID())
      setSaved(true)
      setReason('')
      onSaved()
    } catch (reason) {
      setError(reason)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Section
      title="Tier and entitlement"
      description="Leave a field empty to make it “not configured” rather than zero. A tier change does not alter grants already issued."
    >
      {saved ? <Alert tone="success" title="Saved">The new entitlement is in effect for future admissions.</Alert> : null}
      <div className="form-grid">
        <Field label="Tier" hint="Advanced never implies Platform Admin." required>
          <select value={tier} onChange={(event) => setTier(event.target.value as Tier)}>
            <option value="basic">Basic Member</option>
            <option value="gpu">GPU Member</option>
            <option value="advanced">All-Pool Member</option>
          </select>
        </Field>
        <Field label="Account status" required>
          <select value={status} onChange={(event) => setStatus(event.target.value as 'active' | 'suspended')}>
            <option value="active">Active</option>
            <option value="suspended">Suspended</option>
          </select>
        </Field>
        <Field label="CPU limit" hint="vCPU; empty means not configured.">
          <input type="number" min={0} step={0.5} value={cpu} onChange={(event) => setCpu(event.target.value)} />
        </Field>
        <Field label="Memory limit" hint="GiB.">
          <input type="number" min={0} step={0.5} value={memory} onChange={(event) => setMemory(event.target.value)} />
        </Field>
        <Field label="Standard GPU limit">
          <input type="number" min={0} step={1} value={gpuStandard} onChange={(event) => setGpuStandard(event.target.value)} />
        </Field>
        <Field label="Premium GPU limit" hint="Kept at 0 while no premium hardware is installed.">
          <input type="number" min={0} step={1} value={gpuPremium} onChange={(event) => setGpuPremium(event.target.value)} />
        </Field>
        <Field label="Concurrent workspaces">
          <input type="number" min={0} step={1} value={workspaces} onChange={(event) => setWorkspaces(event.target.value)} />
        </Field>
        <Field label="Home capacity" hint="GiB. Empty means Home is not configured and launch stays blocked.">
          <input type="number" min={0} step={1} value={home} onChange={(event) => setHome(event.target.value)} />
        </Field>
      </div>
      <Field label="Change reason" hint="Required for the audit trail." required>
        <input type="text" maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
      </Field>
      {error ? <ErrorState error={error} compact /> : null}
      <div className="form-actions">
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>
          {busy ? 'Saving…' : 'Save entitlement'}
        </button>
        <span className="muted small">Downgrades do not stop running workspaces; over-budget usage is shown to the member.</span>
      </div>
    </Section>
  )
}

function HomeSection({ user, onChanged }: { user: AdminUser; onChanged: () => void }) {
  const { api } = usePortal()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const provision = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.adminProvisionHome(user.subject.coder_user_id, null, crypto.randomUUID())
      onChanged()
    } catch (reason) {
      setError(reason)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Section title="Storage provisioning" description="Storage setup for this member. Repeated submissions reuse the running task.">
      {error ? <ErrorState error={error} compact /> : null}
      <HomeCard home={user.home} isAdmin onProvision={provision} busy={busy} />
      {user.home.provision_task_id ? (
        <p className="quota-footnote">
          Setup task <span className="mono">{user.home.provision_task_id}</span> is in progress. The status above
          updates after a refresh.
        </p>
      ) : null}
    </Section>
  )
}
