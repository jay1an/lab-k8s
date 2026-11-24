import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { HomeCard } from '../../components/HomeCard'
import { SSDSection } from './SSDSection'
import { CopyButton } from '../../components/CopyButton'
import { Alert, ErrorState, Field, PageHeader, Section, Skeleton } from '../../components/ui'
import { formatCpu, formatBytes, formatLimit, tierLabel } from '../../lib/format'
import type { AdminUser, Budget, Tier } from '../../api/types'
import { copy } from '../../i18n/zh'
import { ApiError } from '../../api/client'
import { refreshPortalData } from '../../lib/refresh'

export function AdminUserPage() {
  const { userId } = useParams<{ userId: string }>()
  const { api } = usePortal()
  const state = useAsync(() => api.adminGetUser(userId ?? ''), [api, userId])

  useEffect(() => {
    if (state.data?.home.status !== 'PROVISIONING') return
    let ticks = 0
    const timer = setInterval(() => {
      ticks += 1
      if (ticks > 60) {
        clearInterval(timer)
        return
      }
      state.reload()
    }, 5000)
    return () => clearInterval(timer)
  }, [state.data?.home.status, state.reload, userId])

  return (
    <>
      <PageHeader
        title={copy.admin.manageTitle}
        description={copy.admin.manageDesc}
        actions={
          <Link className="btn btn-ghost" to="/admin/users">
            {copy.common.backToUsers}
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
            <summary>{copy.overview.accountDetails}</summary>
            <div className="identity-details-body">
              <span className="muted small">{copy.overview.stableId}</span>
              <code className="mono identity-uuid">{state.data.subject.coder_user_id}</code>
              <CopyButton value={state.data.subject.coder_user_id} />
            </div>
          </details>

          <UserEditor user={state.data} onSaved={state.reload} />

          <Section title={copy.admin.currentUse} description={copy.admin.currentUseDesc}>
            <dl className="definitions definitions-wide">
              <div className="definition">
                <dt>已用 CPU</dt>
                <dd>{formatCpu(state.data.usage.cpu_millicores)}</dd>
              </div>
              <div className="definition">
                <dt>已用内存</dt>
                <dd>{formatBytes(state.data.usage.memory_bytes)}</dd>
              </div>
              <div className="definition">
                <dt>已用标准 GPU</dt>
                <dd>{state.data.usage.gpu_standard ?? '未知'}</dd>
              </div>
              <div className="definition">
                <dt>工作区数量</dt>
                <dd>{state.data.usage.workspaces ?? '未知'}</dd>
              </div>
            </dl>
          </Section>

          <HomeSection user={state.data} onChanged={state.reload} />
          <SSDSection user={state.data} />
        </>
      ) : null}
    </>
  )
}

function toGib(bytes: number | null): string {
  if (bytes === null) return ''
  return String(Math.round((bytes / 1024 ** 2) * 1000) / 1000 / 1024)
}

function fromGib(value: string): number | null {
  if (value.trim() === '') return null
  const gib = Number(value)
  if (!Number.isFinite(gib) || gib < 0) return null
  // 目标允许 MiB 对齐的小数 GiB；不把 0.1 等输入悄悄舍入成整 GiB。
  return Math.round(gib * 1024) * 1024 ** 2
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
  const [saveState, setSaveState] = useState<'idle' | 'target' | 'adjusting' | 'effective'>('idle')

  useEffect(() => {
    if (saveState === 'idle') return
    const target = user.limits.home_bytes ?? null
    const actual = user.home.quota.hard_limit_bytes ?? null
    if (user.home.status === 'PROVISIONING') setSaveState('adjusting')
    else if (user.home.status === 'READY' && actual !== null && target !== null && actual === target) setSaveState('effective')
    else if (user.home.status === 'NOT_CONFIGURED') setSaveState('target')
  }, [saveState, user.home.status, user.home.quota.hard_limit_bytes, user.limits.home_bytes])

  const applyUser = (value: AdminUser) => {
    setTier(value.subject.tier)
    setStatus(value.subject.status)
    setCpu(value.limits.cpu_millicores === null ? '' : String((value.limits.cpu_millicores ?? 0) / 1000))
    setMemory(toGib(value.limits.memory_bytes ?? null))
    setGpuStandard(value.limits.gpu_standard === null ? '' : String(value.limits.gpu_standard ?? 0))
    setGpuPremium(value.limits.gpu_premium === null ? '' : String(value.limits.gpu_premium ?? 0))
    setWorkspaces(value.limits.max_workspaces === null ? '' : String(value.limits.max_workspaces ?? 0))
    setHome(toGib(value.limits.home_bytes ?? null))
  }

  const save = async () => {
    setBusy(true)
    setError(null)
    setSaveState('idle')
    try {
      if (!reason.trim()) throw new Error('reason required')
      const limits: Budget = {
        cpu_millicores: cpu.trim() === '' ? null : Math.round(Number(cpu) * 1000),
        memory_bytes: fromGib(memory),
        gpu_standard: numOrNull(gpuStandard),
        gpu_premium: numOrNull(gpuPremium),
        max_workspaces: numOrNull(workspaces),
        home_bytes: fromGib(home),
        scratch_bytes: user.limits.scratch_bytes ?? null,
      }
      if (user.home.status !== 'NOT_CONFIGURED' && (limits.home_bytes === null || limits.home_bytes === 0)) {
        throw new Error(copy.admin.homeCannotUnset)
      }
      const targetBytes = limits.home_bytes ?? null
      const usedBytes = user.home.quota.used_bytes ?? null
      if (targetBytes !== null && usedBytes !== null && targetBytes < usedBytes) {
        throw new Error(copy.admin.homeBelowUsed)
      }
      const updated = await api.adminUpdateUser(user.subject.coder_user_id, { tier, status, limits, reason: reason.trim() }, crypto.randomUUID())
      applyUser(updated)
      const target = updated.limits.home_bytes
      const actual = updated.home.quota.hard_limit_bytes
      if (updated.home.status === 'PROVISIONING') setSaveState('adjusting')
      else if (updated.home.status === 'NOT_CONFIGURED') setSaveState('target')
      else if (actual !== null && target !== null && actual === target) setSaveState('effective')
      else setSaveState('target')
      setReason('')
      onSaved()
      refreshPortalData()
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 409) {
        setError(new Error(copy.admin.homeBusy))
      } else {
        setError(reason)
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <Section title={copy.admin.tierTitle} description={copy.admin.tierDesc}>
      {saveState !== 'idle' ? (
        <Alert
          tone={saveState === 'effective' ? 'success' : 'info'}
          title={
            saveState === 'effective'
              ? copy.home.effectiveTitle
              : saveState === 'adjusting'
                ? copy.home.adjustingTitle
                : copy.home.targetSaved
          }
        >
          {saveState === 'effective'
            ? copy.home.effectiveBody
            : saveState === 'adjusting'
              ? copy.admin.homeAdjusting
              : copy.admin.homeTargetSaved}
        </Alert>
      ) : null}
      <div className="form-grid">
        <Field label={copy.admin.tier} hint={copy.admin.tierHint} required>
          <select value={tier} onChange={(event) => setTier(event.target.value as Tier)}>
            <option value="basic">基础成员</option>
            <option value="gpu">GPU 成员</option>
            <option value="advanced">全池成员</option>
          </select>
        </Field>
        <Field label={copy.admin.accountStatus} required>
          <select value={status} onChange={(event) => setStatus(event.target.value as 'active' | 'suspended')}>
            <option value="active">{copy.admin.active}</option>
            <option value="suspended">{copy.admin.suspended}</option>
          </select>
        </Field>
        <Field label={copy.admin.cpuLimit} hint={copy.admin.cpuLimitHint}>
          <input type="number" min={0} step={0.5} value={cpu} onChange={(event) => setCpu(event.target.value)} />
        </Field>
        <Field label={copy.admin.memoryLimit} hint="单位 GiB。">
          <input type="number" min={0} step={0.5} value={memory} onChange={(event) => setMemory(event.target.value)} />
        </Field>
        <Field label={copy.admin.gpuStandardLimit}>
          <input type="number" min={0} step={1} value={gpuStandard} onChange={(event) => setGpuStandard(event.target.value)} />
        </Field>
        <Field label={copy.admin.gpuPremiumLimit} hint={copy.admin.gpuPremiumHint}>
          <input type="number" min={0} step={1} value={gpuPremium} onChange={(event) => setGpuPremium(event.target.value)} />
        </Field>
        <Field label={copy.admin.workspaceLimit}>
          <input type="number" min={0} step={1} value={workspaces} onChange={(event) => setWorkspaces(event.target.value)} />
        </Field>
        <Field label={copy.admin.homeCapacity} hint={copy.admin.homeCapacityHint}>
          <input type="number" min={0} step={0.001} value={home} onChange={(event) => setHome(event.target.value)} />
          <p className="muted small">
            {copy.admin.homeActualHint}：
            {user.home.quota.hard_limit_bytes !== null
              ? formatLimit(user.home.quota.hard_limit_bytes)
              : copy.home.actualUnknown}
          </p>
        </Field>
      </div>
      <Field label={copy.admin.changeReason} hint={copy.admin.changeReasonHint} required>
        <input type="text" maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
      </Field>
      {error ? (
        error instanceof ApiError ? (
          <ErrorState error={error} compact />
        ) : (
          <p className="field-error" role="alert">
            {error instanceof Error ? error.message : copy.admin.saveFailed}
          </p>
        )
      ) : null}
      <div className="form-actions">
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>
          {busy ? copy.admin.submitting : copy.admin.saveEntitlement}
        </button>
        <span className="muted small">{copy.admin.downgradeNote}</span>
      </div>
    </Section>
  )
}

function HomeSection({ user, onChanged }: { user: AdminUser; onChanged: () => void }) {
  const { api } = usePortal()
  const [busy, setBusy] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const provision = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.adminProvisionHome(user.subject.coder_user_id, null, crypto.randomUUID())
      setSubmitted(true)
      onChanged()
      refreshPortalData()
    } catch (reason) {
      setError(reason)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Section title={copy.admin.storageTitle} description={copy.admin.storageDesc}>
      {error ? <ErrorState error={error} compact /> : null}
      {submitted || user.home.status === 'PROVISIONING' ? (
        <Alert tone="info" title={copy.home.taskSubmitted}>
          {copy.home.taskSubmittedBody}
        </Alert>
      ) : null}
      <HomeCard home={user.home} limitBytes={user.limits.home_bytes} isAdmin onProvision={provision} busy={busy} />
      {user.home.provision_task_id ? (
        <p className="quota-footnote">{copy.admin.setupTask(user.home.provision_task_id)}</p>
      ) : null}
    </Section>
  )
}
