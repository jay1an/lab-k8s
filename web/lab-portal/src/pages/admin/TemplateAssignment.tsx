import { useRef, useState } from 'react'
import { ApiError } from '../../api/client'
import { templateGPU, templateRef, type ResourceTemplate } from '../../api/resourceTemplates'
import { gpuLabel, type StudentService } from '../../api/studentServices'
import type { AdminUser, UpdateUser } from '../../api/types'
import { Alert, Field, Modal, Skeleton } from '../../components/ui'
import { useMutationKey } from '../../hooks/useMutationKey'
import { useResourceTemplates } from '../../hooks/useResourceTemplates'
import { textLimit } from '../../lib/applications'
import { memberSettings } from '../../lib/memberBudget'
import { GiB, quotaGiB } from '../../lib/resourceUnits'
import { usePortal } from '../../portal/PortalProvider'
import './templates.css'

type Props = {
  user: AdminUser
  student?: StudentService
  unavailable: boolean
  close: () => void
  saved: (next: AdminUser) => void
}

const refKey = (t: ResourceTemplate) => t.id + ':' + t.revision

function problem(error: unknown) {
  switch (error instanceof ApiError && error.details?.reason) {
    case 'student_busy':
      return '新额度低于占用量，或 GPU 仍在使用。请先停止相关工作区或训练。'
    case 'student_custom':
      return '该账号单独配置了 GPU，请保留原权限。'
    case 'template_changed':
      return '模板已变更，请重新选择。'
    case 'active_compute':
      return '调整个人盘前请先停止工作区和训练。'
    case 'home_migration_in_progress':
    case 'home_adjustment_in_progress':
      return '个人盘正在调整，请结束后再试。'
    case 'settings_changed':
    case 'student_changed':
      return '成员设置有变化，请关闭后刷新。'
    default:
      return '未能确认套用结果，请重试或刷新成员核对。'
  }
}

function Changes({ user, choice }: { user: AdminUser; choice: ResourceTemplate }) {
  const current = memberSettings(user)
  const { quota } = user.home
  const home = Math.max(quota.hard_limit_bytes ?? 0, quota.requested_bytes ?? 0, user.limits.home_bytes ?? 0)
  const rows = [
    ['CPU 核数', current.limits.cpu_millicores, choice.cores],
    ['内存（GiB）', current.limits.memory_bytes, choice.memory_gib],
    ['并发工作区数', current.limits.max_workspaces, choice.workspaces],
    ['个人盘（GiB）', quotaGiB(home), quotaGiB(Math.max(home, choice.home_gib * GiB))],
    ['每月模拟积分', current.credits, choice.monthly_credits],
  ]
  return (
    <>
      <table className="template-changes">
        <thead>
          <tr>
            <th>配置项</th>
            <th>当前</th>
            <th>套用后</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([field, previous, next]) => (
            <tr key={field}>
              <th scope="row">{field}</th>
              <td>{previous || '未配置'}</td>
              <td>{String(previous) !== String(next) ? <strong>{next}</strong> : next}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {home !== choice.home_gib * GiB && (
        <div className="muted small">
          {home > choice.home_gib * GiB ? '模板的个人盘较小，保留原容量。' : '将扩大个人盘，扩容后无法缩小。'}
        </div>
      )}
    </>
  )
}

export function TemplateAssignment({ user, student, unavailable, close, saved }: Props) {
  const { api } = usePortal()
  const templates = useResourceTemplates()
  const [selected, setSelected] = useState('')
  const [apply, setApply] = useState(false)
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [opened] = useState({
    user: user.settings_revision,
    student: student?.revision,
    owner: user.subject.coder_user_id,
  })
  const key = useMutationKey()
  const lock = useRef(false)
  const choice = templates.data?.find((t) => refKey(t) === selected)
  const changed =
    opened.user !== user.settings_revision ||
    opened.owner !== user.subject.coder_user_id ||
    opened.student !== student?.revision
  const gpu =
    student && !student.retirement && user.gpu_access_managed && choice
      ? { ...student.settings, ...templateGPU(choice) }
      : undefined
  const differs =
    gpu && student && (student.settings.gpus !== gpu.gpus || student.settings.training !== gpu.training)
  const note = textLimit(reason)
  const blocked =
    !choice ||
    changed ||
    !opened.user ||
    !reason.trim() ||
    !!note.excess ||
    unavailable ||
    busy ||
    templates.loading
  const dismiss = () => {
    if (!lock.current) close()
  }

  async function submit() {
    if (blocked || !choice || !opened.user || lock.current) return
    const include = !!(apply && differs)
    const body: UpdateUser = {
      expected_revision: opened.user,
      reason: reason.trim(),
      template: {
        ...templateRef(choice),
        apply_gpu: include,
        ...(include ? { service_revision: opened.student } : {}),
      },
    }
    lock.current = true
    setBusy(true)
    setError('')
    try {
      const next = await api.adminUpdateUser(opened.owner, body, key([opened.owner, body]))
      if (next.subject.coder_user_id !== opened.owner || !next.settings_revision) throw new Error()
      saved(next)
    } catch (err) {
      setError(problem(err))
      if (err instanceof ApiError && err.details?.reason === 'template_changed') templates.reload()
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  return (
    <Modal
      title={'为 @' + user.subject.username + ' 套用模板'}
      onClose={dismiss}
      dismissDisabled={busy}
      footer={
        <>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={dismiss}>
            取消
          </button>
          <button type="button" className="btn btn-primary" disabled={blocked} onClick={submit}>
            {busy ? '正在保存…' : '确认套用'}
          </button>
        </>
      }
    >
      {templates.error ? (
        <Alert
          tone="warning"
          action={
            <button type="button" className="btn btn-secondary" onClick={templates.reload}>
              重试
            </button>
          }
        >
          暂时无法读取模板。
        </Alert>
      ) : !templates.data ? (
        <Skeleton lines={3} />
      ) : !templates.data.length ? (
        <p>请先在成员管理的「资源模板」里新建模板。</p>
      ) : (
        <div className="template-assignment">
          <Field label="资源模板">
            <select
              disabled={busy || changed}
              value={choice ? selected : ''}
              onChange={(event) => {
                setSelected(event.target.value)
                setApply(false)
                setError('')
              }}
            >
              <option disabled value="">
                选择模板
              </option>
              {templates.data.map((t) => (
                <option value={refKey(t)} key={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </Field>
          {choice && (
            <>
              <Changes user={user} choice={choice} />
              {differs && gpu && student ? (
                <label className="template-gpu">
                  <input
                    type="checkbox"
                    checked={apply}
                    disabled={busy}
                    onChange={(event) => setApply(event.target.checked)}
                  />
                  <span>
                    同时更新 GPU 权限
                    <small>
                      {gpuLabel(student.settings)} → {gpuLabel(gpu)}
                    </small>
                  </span>
                </label>
              ) : (
                <span className="muted small">保留当前 GPU 权限。</span>
              )}
              <Field label="变更原因" required hint={note.hint}>
                <input
                  value={reason}
                  disabled={busy}
                  aria-invalid={!!note.excess}
                  onChange={(e) => setReason(e.target.value)}
                />
              </Field>
            </>
          )}
          {(changed || error) && (
            <Alert tone="warning">{changed ? '成员设置有变化，请关闭后重新核对。' : error}</Alert>
          )}
        </div>
      )}
    </Modal>
  )
}
