import { useRef, useState, type FormEvent } from 'react'
import { Pencil } from 'lucide-react'
import { ApiError } from '../../api/client'
import type { CreatedMember } from '../../api/members'
import { Alert, Field, Modal } from '../../components/ui'
import { usePortal } from '../../portal/PortalProvider'
import { roles } from './MemberDialog'

function action(item: CreatedMember) {
  if (item.pending_display_name) return '继续更新姓名'
  return item.display_name ? '修改姓名' : '补录姓名'
}

type Trigger = {
  member: CreatedMember
  open: (member: CreatedMember) => void
  disabled?: boolean
}

export function MemberNameButton({ member, open, disabled }: Trigger) {
  const { api, me } = usePortal()
  if (
    !me?.subject.is_admin ||
    !api.adminSetMemberName ||
    !member.name_revision ||
    member.stage === 'incomplete' ||
    member.username === me.subject.username ||
    member.coder_user_id === me.subject.coder_user_id
  )
    return null
  const label = action(member)
  return (
    <button
      type="button"
      className="btn btn-ghost btn-small edit-member-name"
      disabled={disabled}
      title={label}
      aria-label={label + ' · ' + member.username}
      onClick={() => open(member)}
    >
      <Pencil aria-hidden="true" />
      {(!member.display_name || member.pending_display_name) && label}
    </button>
  )
}

type Props = {
  target: CreatedMember
  close: () => void
  complete: (message: string) => void
  refresh: () => void
}

export function MemberNameDialog({ target, close, complete, refresh }: Props) {
  const { api } = usePortal()
  const [name, setName] = useState(target.pending_display_name ?? target.display_name)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const [pending, setPending] = useState(!!target.pending_display_name)
  const [stale, setStale] = useState(false)
  const submitting = useRef(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    const value = name.trim()
    if (!api.adminSetMemberName || stale || submitting.current || value === target.display_name) return
    if (!value || [...value].length > 64 || !/\p{L}/u.test(value)) {
      setProblem('请填写姓名，最多 64 个字符。')
      return
    }
    submitting.current = true
    setBusy(true)
    setProblem('')
    try {
      await api.adminSetMemberName(target, value)
      complete('姓名已更新。本人重新登录后，网盘和 Coder 会显示新姓名。')
    } catch (error) {
      const reason = error instanceof ApiError ? error.details?.reason : null
      if (reason === 'display_name') {
        setProblem('请检查姓名，不能只填账号或称呼。')
        setPending(false)
      } else if (error instanceof ApiError && [401, 403, 404, 409].includes(error.status)) {
        setStale(true)
        setProblem(
          reason === 'name_changed'
            ? '姓名已由其他管理员处理，请刷新后核对。'
            : '账号或权限已变化，请刷新后核对。',
        )
      } else {
        setName(value)
        setPending(true)
        setProblem('暂时无法确认结果。请重试同一姓名，或稍后从成员列表继续。')
      }
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  function dismiss() {
    if (busy) return
    close()
    if (pending || stale || target.pending_display_name) refresh()
  }

  return (
    <Modal
      title={action(target)}
      onClose={dismiss}
      footer={
        <>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={dismiss}>
            {stale ? '关闭并刷新' : '取消'}
          </button>
          {!stale && (
            <button
              type="submit"
              form="member-name-form"
              className="btn btn-primary"
              disabled={busy || !name.trim() || name.trim() === target.display_name}
            >
              {busy ? '保存中…' : pending ? '继续更新' : '保存姓名'}
            </button>
          )}
        </>
      }
    >
      <form id="member-name-form" className="member-form" onSubmit={submit} autoComplete="off">
        <div className="member-target">
          <strong>{target.username}</strong>
          <span>{[roles[target.role], target.display_name].filter(Boolean).join(' · ')}</span>
        </div>
        <Field label="姓名">
          <input
            data-initial-focus
            value={name}
            onChange={(e) => {
              setName(e.target.value)
              setProblem('')
            }}
            disabled={busy || stale}
            readOnly={pending}
          />
        </Field>
        {problem ? <Alert tone="warning">{problem}</Alert> : <small>登录账号和已归档的论文保持不变。</small>}
      </form>
    </Modal>
  )
}
