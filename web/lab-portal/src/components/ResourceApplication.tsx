import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ResourceFields } from './ResourceFields'
import { formatSpec } from '../api/client'
import type { AccessRequest, Me } from '../api/types'
import { requestPools as names, type WorkspacePool as Choice } from '../lib/workspace_catalog'
import { useSubmitApplication } from '../hooks/useSubmitApplication'
import { useApplicationFields } from '../portal/ApplicationDrafts'
import { useWorkspaceReturn } from '../portal/WorkspaceDraft'
import { hasTaskAccess, type RunChoice } from '../lib/trainingCapacity'
import { taskLink } from '../lib/trainingOffer'
import { useExtraCapacity } from '../hooks/useExtraCapacity'
import { extraCapacityConflict } from '../lib/applications'
import { useVisiblePoll } from '../hooks/useVisiblePoll'
import { usePendingRequest } from '../hooks/usePendingRequest'
import { Alert, ErrorState, Field, Pill, Skeleton } from '../components/ui'
import { formatDateTime, formatDuration } from '../lib/format'
import { requestTierView, tierLabel } from '../lib/gpu_display'
import { copy } from '../i18n/zh'
import { requestInput } from '../lib/requestInput'

const labels = copy.requestForm

export function Application({
  me,
  pool,
  maxHours,
  selector,
  taskConfig,
  mode,
}: {
  me: Me
  mode?: React.ReactNode
  taskConfig?: RunChoice & { limit: number; fixed: boolean }
  pool: Choice
  maxHours: number
  selector: React.ReactNode
}) {
  const cpu = pool === 'cpu'
  const task = taskConfig != null
  const fixed = !!taskConfig?.fixed
  const workspace = useWorkspaceReturn()
  const setup = !task && workspace?.fields.pool === pool ? workspace.fields : null
  const base = pool === 'gpu-premium' ? me.usage.limits?.gpu_premium : me.usage.limits?.gpu_standard
  const owner = me.subject.coder_user_id
  const use = task ? 'training' : 'workspace'
  const inventory = useExtraCapacity(me, task || cpu ? null : pool)
  const maxCards = taskConfig?.limit ?? inventory.data ?? 16
  const {
    fields,
    change: edit,
    edited,
  } = useApplicationFields([pool, use, fixed && taskConfig?.minutes, fixed && taskConfig?.cards].join('/'), {
    duration: String(taskConfig?.minutes ?? Math.min(maxHours, cpu ? 24 : pool === 'gpu-premium' ? 4 : 6)),
    gpu: String(taskConfig?.cards ?? Math.max(1, (setup?.gpuCount ?? 1) - (base ?? 0))),
    vcpu: setup?.cpu ?? '2',
    memory: setup?.memory ?? '8',
    reason: '',
  })
  const { duration, reason } = fields
  const [attempted, setAttempted] = useState(false)
  const { busy, direct, result, error, clearError, send } = useSubmitApplication(owner, inventory.reload)
  function change(key: keyof typeof fields, value: string) {
    clearError()
    edit(key, value)
  }
  const input = requestInput(fields, { pool, task, maxHours, maxCards })
  const { cards, spec, seconds, validTime, validCount, purpose, validation, body } = input
  const covered = taskConfig && validCount && validTime && hasTaskAccess(me, cards, taskConfig.tier, +duration)
  const pending = usePendingRequest(covered && fixed ? null : pool, use)
  useVisiblePoll(pending.reload, pending.data && !result ? 30_000 : 0, pending.loading)
  const manual = task && !fixed
  const waiting = manual && !pending.error ? pending.data : null
  const changed = extraCapacityConflict(error)
  function submit() {
    if (covered || (pending.data && !pending.error) || (task && (pending.loading || pending.error))) return
    setAttempted(true)
    if (body) void send(body)
  }

  const receipt =
    result ??
    (!manual && !covered && pending.data && !busy && !pending.error
      ? { record: pending.data, existing: true }
      : undefined)
  if (receipt)
    return (
      <Receipt
        record={receipt.record}
        existing={receipt.existing}
        selector={
          receipt.existing ? (
            <>
              {mode}
              {selector}
            </>
          ) : null
        }
      />
    )
  if (task && !covered && !busy && pending.error)
    return <ErrorState error={pending.error} onRetry={pending.reload} />
  if (task && !covered && !busy && !edited && pending.loading && !pending.data) return <Skeleton />
  if (maxCards === 0 && !busy && !task && !cpu)
    return (
      <section className="desk-panel setup-form">
        {mode}
        {selector}
        <Alert title="暂无额外显卡可申请" tone="warning">
          <Link to="/grants">查看我的授权</Link>
        </Alert>
      </section>
    )
  if (direct)
    return (
      <section className="desk-panel setup-form">
        <h2>该资源可直接使用</h2>
        {mode}
        {selector}
        <div>
          <Link className="btn btn-primary" to={'/workspaces/new?pool=' + pool}>
            创建工作区
          </Link>
        </div>
      </section>
    )

  return (
    <form
      className="desk-panel setup-form"
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      {mode && <fieldset disabled={busy}>{mode}</fieldset>}
      <header>
        <h2>
          {fixed ? names[pool] + ' · ' + cards + ' 张' : task ? '单次训练' : cpu ? '申请 CPU' : '申请额外 GPU'}
        </h2>
        {task ? (
          <span className="muted small">调度到显卡后开始计时</span>
        ) : (
          !cpu && base != null && <span className="muted small">基础额度 {base} 张</span>
        )}
      </header>
      {me.home.status !== 'READY' || !me.home.quota.configured ? (
        <Alert tone="warning" title="个人盘尚未就绪">
          可以先提交申请，使用前请检查<Link to="/storage">个人磁盘</Link>。
        </Alert>
      ) : null}
      <fieldset disabled={busy}>
        <ResourceFields
          input={input}
          change={change}
          selector={selector}
          fixed={fixed}
          capacityKnown={inventory.data != null}
          attempted={attempted}
        />
        {waiting && (
          <Alert title="有一份训练申请正在审批">
            <Link to={'/requests/' + encodeURIComponent(waiting.id)}>查看申请</Link>
          </Alert>
        )}
        {covered ? (
          <strong role="status">已有匹配的训练额度</strong>
        ) : waiting ? null : (
          <Field label="申请用途" required hint={purpose.hint}>
            <textarea
              value={reason}
              aria-invalid={purpose.excess > 0}
              rows={4}
              placeholder={task ? '例如，训练图像分类模型' : '填写实验内容和需要这些资源的原因'}
              onChange={(event) => change('reason', event.target.value)}
            />
          </Field>
        )}
      </fieldset>
      {!waiting && !covered && attempted && validation && (
        <div role="alert" className="field-error">
          {validation}
        </div>
      )}
      {changed ? (
        <p className="field-error" role="alert">
          {changed}
        </p>
      ) : error ? (
        <ErrorState error={error} compact />
      ) : null}
      <footer className="application-actions">
        {validTime && (cpu || validCount) && (
          <span aria-live="polite">
            {cpu ? formatSpec(spec) : task ? '本次训练共 ' + cards + ' 张 GPU' : '额外 ' + cards + ' 张'} ·{' '}
            {formatDuration(seconds)}
          </span>
        )}
        <Link
          className="btn btn-ghost"
          {...(workspace && !task ? workspace.link : { to: fixed ? '/training' : '/requests' })}
        >
          {copy.common.cancel}
        </Link>
        {covered ? (
          <Link className="btn btn-primary" {...taskLink({ tier: taskConfig.tier, cards, minutes: +duration })}>
            新建 GPU 任务
          </Link>
        ) : waiting ? null : (
          <button className="btn btn-primary" type="submit" disabled={busy || (task && pending.loading)}>
            {busy ? labels.submitting : labels.submit}
          </button>
        )}
      </footer>
    </form>
  )
}

function Receipt({
  record,
  existing,
  selector,
}: {
  record: AccessRequest
  existing: boolean
  selector: React.ReactNode
}) {
  const tier = requestTierView(record)
  return (
    <section className="desk-panel setup-form">
      {selector}
      <header>
        <h2>{existing ? '该资源池已有待审批申请' : labels.submittedTitle}</h2>
        <Pill tone="warning">{labels.statusPending}</Pill>
      </header>
      <div>
        <strong>
          {tier ? tierLabel(tier) : formatSpec(record.spec)} · {formatDuration(record.duration_seconds)}
        </strong>
        <div className="muted small">{formatDateTime(record.created_at)}</div>
        {record.reason && <p className="application-purpose">{record.reason}</p>}
      </div>
      <div className="application-actions">
        <Link className="btn btn-secondary" to="/requests">
          我的申请
        </Link>
        <Link className="btn btn-primary" to={'/requests/' + encodeURIComponent(record.id)}>
          {labels.viewRequest}
        </Link>
      </div>
    </section>
  )
}
