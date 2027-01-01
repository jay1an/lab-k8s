import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../../api/client'
import { activityLabel, type StudentService } from '../../api/studentServices'
import type { AdminUser } from '../../api/types'
import { Alert, ErrorState, Field, Modal, Pill } from '../../components/ui'
import { copy } from '../../i18n/zh'
import { textLimit } from '../../lib/applications'
import {
  compareEdits,
  memberPatch,
  memberSettings,
  quotaFields,
  type MemberSettings,
} from '../../lib/memberBudget'
import { homeTargetReached } from '../../lib/homeDisk'
import { refreshPortalData } from '../../lib/refresh'
import { TemplateAssignment } from './TemplateAssignment'
import { usePortal } from '../../portal/PortalProvider'

const labels = copy.admin
const resizeMessages = new Map([
  ['home_shrink_unsupported', labels.homeGrowOnly],
  ['below_used_bytes', labels.homeBelowUsed],
  ['active_compute', labels.homeBusy],
  ['home_migration_in_progress', labels.homeMigrating],
  ['home_adjustment_in_progress', labels.homeAdjusting],
])

interface SaveResult {
  revision: string
  resizeTarget?: number
}

interface EditorProps {
  user: AdminUser
  student?: StudentService
  unavailable: boolean
  refreshing: boolean
  refresh: () => void
  onSaved: (response: AdminUser) => void
}

export function MemberSettingsForm({ user, student, unavailable, refreshing, refresh, onSaved }: EditorProps) {
  const [assign,setAssign]=useState(false)
  const managed = !!student || !!user.gpu_access_managed
  const occupied = student ? activityLabel(student) : ''
  const { api } = usePortal()
  const current = memberSettings(user)
  const [edit, setEdit] = useState<{ original: AdminUser; draft: MemberSettings }>()
  const draft = edit?.draft ?? current
  // Wait for a new detail response after a conflict. If another admin
  // reverted a change, the new snapshot can legitimately have the same
  // revision. A changed revision still goes through compareEdits.
  const [rejectedAt, setRejectedAt] = useState<AdminUser>()
  const rejected = rejectedAt === user
  const conflict =
    edit && user.settings_revision && (edit.original.settings_revision !== user.settings_revision ||
      edit.original.training_access?.revision !== user.training_access?.revision)
      ? compareEdits(edit.original, user, draft)
      : undefined
  const changed = !!conflict || rejected || !user.settings_revision
  const [reason, setReason] = useState('')
  const note = textLimit(reason)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [confirm, setConfirm] = useState(false)
  const [saved, setSaved] = useState<SaveResult>()
  const lock = useRef(false)
  const retry = useRef<{ payload: string; key: string }>()
  const form = useRef<HTMLFormElement>(null)
  const warning = useRef<HTMLDivElement>(null)
  const resolve = (kept?: MemberSettings) => {
    setEdit(kept ? { original: user, draft: kept } : undefined)
    retry.current = undefined
    setRejectedAt(undefined)
    if (!kept) setReason('')
    setError(null)
    setConfirm(false)
  }
  useEffect(() => {
    if (changed) setConfirm(false)
    if (rejected) warning.current?.focus()
  }, [changed, rejected])

  const update = (patch: Partial<MemberSettings>) => {
    setSaved(undefined)
    setError(null)
    setRejectedAt(undefined)
    setEdit({ original: edit?.original ?? user, draft: { ...draft, ...patch } })
  }
  const statusChanged = draft.status !== current.status
  const disabling = draft.status === 'suspended'
  const pauseBlocked = !!occupied && statusChanged && disabling
  const save = async (confirmed = false) => {
    if (unavailable || changed || lock.current || pauseBlocked) return
    setError(null)
    setSaved(undefined)
    try {
      if (
        form.current &&
        Array.from(form.current.querySelectorAll('input')).some((input) => input.validity.badInput)
      ) {
        throw new Error('请检查额度中的数值。')
      }
      const patch = memberPatch(user, draft, reason)
      if (statusChanged && !confirmed) {
        setConfirm(true)
        return
      }
      lock.current = true
      setBusy(true)
      // A timeout leaves the outcome unknown. A deliberate retry of the
      // same member, revision, values and reason must use the original key.
      const payload = JSON.stringify([user.subject.coder_user_id, patch])
      const key = retry.current?.payload === payload ? retry.current.key : crypto.randomUUID()
      retry.current = { payload, key }
      const updated = await api.adminUpdateUser(user.subject.coder_user_id, patch, key)
      retry.current = undefined
      if (updated.subject.coder_user_id !== user.subject.coder_user_id || !updated.settings_revision)
        throw new Error('未能确认保存结果，请刷新成员。')
      onSaved(updated)
      setSaved({
        revision: updated.settings_revision,
        resizeTarget: updated.home.status === 'PROVISIONING' ? (patch.limits?.home_bytes ?? undefined) : undefined,
      })
      setRejectedAt(undefined)
      setEdit(undefined)
      setReason('')
      setConfirm(false)
      refreshPortalData()
    } catch (failure) {
      if (failure instanceof ApiError && !failure.uncertainWrite) retry.current = undefined
      const reason = failure instanceof ApiError && failure.status === 409 ? failure.details?.reason : undefined
      const missingEndpoint = failure instanceof ApiError && (failure.status === 404 || failure.status === 405)
      if (reason === 'settings_changed' || reason === 'settings_revision_required' || missingEndpoint) {
        setConfirm(false)
        setRejectedAt(user)
        refresh()
      } else {
        const resizing = draft.limits.home_bytes !== current.limits.home_bytes
        const hint = resizing && typeof reason === 'string' && resizeMessages.get(reason)
        setError(hint ? new Error(hint) : failure)
      }
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  const message = error ? (
    error instanceof ApiError ? (
      <ErrorState error={error} compact />
    ) : (
      <p className="field-error" role="alert">
        {error instanceof Error ? error.message : labels.saveFailed}
      </p>
    )
  ) : null
  const hasDraft=!!edit || !!reason
  return (<>
    {assign && <TemplateAssignment user={user} student={student} unavailable={unavailable || refreshing || changed}
      close={()=>setAssign(false)} saved={next=>{
        setAssign(false)
        setError(null)
        onSaved(next)
        setSaved({revision:next.settings_revision!, resizeTarget:next.home.status==='PROVISIONING'?next.limits.home_bytes??undefined:undefined})
        refreshPortalData()
      }}/>}
    <form
      className="desk-panel member-settings"
      ref={form}
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
    >
      <header>
        <h2>计算额度与门户状态</h2>
        {!!api.resourceTemplates && !!user.home.quota.hard_limit_bytes &&
          <button className="btn btn-secondary btn-small" type="button" onClick={()=>setAssign(true)}
            disabled={hasDraft || unavailable || changed || busy || refreshing}
            title={hasDraft?'请先保存或取消修改':undefined}>套用模板</button>}
      </header>
      {rejectedAt && !changed && !unavailable && !error && (
        <Alert tone="warning">上次修改没有保存。已重新核对成员设置，请确认草稿后再保存。</Alert>
      )}
      {changed && (
        <div ref={warning} tabIndex={-1} className="member-conflict">
          {conflict ? (
            <Alert tone="warning" title="成员设置已更新">
              {conflict.changes.map((item) => (
                <div key={item}>{item}</div>
              ))}
              <p>
                {conflict.merged
                  ? '你修改了其他额度，保留后仍需手动保存。'
                  : '下方保留了你的草稿。载入新设置会清除草稿。'}
              </p>
              <div className="member-conflict-actions">
                {conflict.merged && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={unavailable || refreshing || busy}
                    onClick={() => resolve(conflict.merged)}
                  >
                    保留我的修改
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-ghost"
                  disabled={unavailable || refreshing || busy}
                  onClick={() => resolve()}
                >
                  {conflict.merged ? '放弃草稿' : '载入新设置'}
                </button>
              </div>
            </Alert>
          ) : (
            <Alert
              tone="warning"
              title={refreshing ? '正在读取最新设置' : '需要重新读取成员设置'}
              action={
                !refreshing && (
                  <button type="button" className="btn btn-secondary" onClick={refresh}>
                    重新读取
                  </button>
                )
              }
            >
              {edit ? '这次没有保存，输入的内容已保留。' : '暂时不能编辑额度。'}
            </Alert>
          )}
        </div>
      )}
      <fieldset disabled={unavailable || busy || changed}>
        <Field
          label="门户账号状态"
          hint={occupied && current.status === 'active' ? occupied + '，暂时无法停用。' : undefined}
        >
          <select
            value={draft.status}
            disabled={!!occupied && current.status === 'active' && !statusChanged}
            onChange={(event) => update({ status: event.target.value as MemberSettings['status'] })}
          >
            <option value="active">{labels.active}</option>
            <option value="suspended" disabled={!!occupied && current.status === 'active'}>
              {labels.suspended}
            </option>
          </select>
        </Field>
        {user.monthly_credits != null && (
          <Field label="每月 GPU 积分（模拟）">
            <input type="number" min={0} max={1000000} step={1} value={draft.credits}
              onChange={event => update({ credits: event.target.value })} />
          </Field>
        )}
        {quotaFields
          .filter(([key]) => !managed || !key.startsWith('gpu_'))
          .map(([key, label, scale]) => (
            <Field key={key} label={label}>
              <input
                type="number"
                min={0}
                step={scale === 1 ? 1 : 'any'}
                value={draft.limits[key]}
                placeholder="未配置"
                onChange={(event) => update({ limits: { ...draft.limits, [key]: event.target.value } })}
              />
            </Field>
          ))}
        {user.training_access && !managed && (
          <Field label="独立训练" hint={
            draft.training === 'disabled' && current.training !== 'disabled'
              ? '保存后撤销未用的训练授权和待审批申请。'
              : draft.training && draft.training !== 'disabled' && !user.training_access.enabled && draft.training === current.training
                ? '暂未就绪，请检查账号和个人盘。'
                : undefined
          }>
            {user.training_access.revision ? (
              <select value={draft.training} disabled={current.status !== 'active'}
                onChange={event => update({ training: event.target.value as MemberSettings['training'] })}>
                <option value="shared">与工作区共用 GPU 额度</option>
                <option value="single">标准卡 1 张 · 每次最多 8 小时</option>
                <option value="approval">每次申请</option>
                <option value="disabled">停用独立训练</option>
              </select>
            ) : <span>尚未开通</span>}
          </Field>
        )}
        <div className="member-reason">
          <Field label={labels.changeReason} required hint={note.hint}>
            <input
              type="text"
              aria-invalid={note.excess > 0}
              value={reason}
              onChange={(event) => {
                setReason(event.target.value)
                setError(null)
                setSaved(undefined)
              }}
            />
          </Field>
        </div>
      </fieldset>
      {!confirm && message}
      <div className="member-save">
        {saved ? (
          <span role="status">
            <SaveNotice saved={saved} user={user} unavailable={unavailable} />
          </span>
        ) : (
          <span className="muted small">
            额度留空表示未配置
          </span>
        )}
        {hasDraft && !changed && <button type="button" className="btn btn-ghost" disabled={busy} onClick={()=>resolve()}>取消修改</button>}
        <button
          type="submit"
          className="btn btn-primary"
          disabled={unavailable || changed || busy || pauseBlocked}
        >
          {busy ? labels.submitting : labels.saveEntitlement}
        </button>
      </div>
      {confirm && !changed && (
        <Modal
          title={disabling ? '确认停用门户账号？' : '确认恢复门户账号？'}
          onClose={() => {
            if (!busy) setConfirm(false)
          }}
          footer={
            <>
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => setConfirm(false)}>
                返回
              </button>
              <button
                type="button"
                className={'btn ' + (disabling ? 'btn-danger' : 'btn-primary')}
                disabled={unavailable || busy || pauseBlocked}
                onClick={() => save(true)}
              >
                {disabling ? '确认停用' : '确认恢复'}
              </button>
            </>
          }
        >
          <p>
            账号　<strong>{user.subject.username}</strong>
          </p>
          {disabling && <p>该成员将无法新建或启动工作区。已有任务和网盘授权请分别核对。</p>}
          {pauseBlocked && <Alert tone="warning">{occupied}，暂时无法停用账号。</Alert>}
          <p>变更原因　{reason}</p>
          {message}
        </Modal>
      )}
    </form>
  </>)
}

function SaveNotice({ saved, user, unavailable }: { saved: SaveResult; user: AdminUser; unavailable: boolean }) {
  if (unavailable || !user.settings_revision) return <Pill tone="warning">已提交，暂时无法核对</Pill>
  if (saved.revision !== user.settings_revision) return <Pill tone="warning">保存后设置已变化</Pill>
  const target = saved.resizeTarget
  if (target == null) return <Pill tone="success">{labels.saved}</Pill>
  if (user.home.status === 'FAILED') return <Pill tone="danger">个人磁盘调整失败</Pill>
  const ready = homeTargetReached(user.home, target) && user.limits.home_bytes === target
  return (
    <Pill tone={ready ? 'success' : 'info'}>{ready ? copy.home.effectiveTitle : copy.home.adjustingTitle}</Pill>
  )
}
