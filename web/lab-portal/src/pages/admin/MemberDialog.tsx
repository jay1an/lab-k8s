import { useEffect, useRef, useState, type FormEvent } from 'react'
import { BookOpen, ChevronRight, Eye, EyeOff, GraduationCap } from 'lucide-react'
import { ApiError } from '../../api/client'
import type { CreatedMember, MemberProfile, MemberRole } from '../../api/members'
import type { StudentProfile } from '../../api/studentSetup'
import { Alert, Field, Modal } from '../../components/ui'
import { usePortal } from '../../portal/PortalProvider'
import './members.css'

export const plans = { starter: '入门开发', research: '日常科研', none: '暂不开通计算' }
export const roles = { student: '学生', teacher: '老师', both: '学生 / 老师' }

type Props = {
  target?: CreatedMember
  profiles: StudentProfile[]
  close: () => void
  complete: (message: string) => void
  refresh: () => void
}

function errorMessage(err: unknown, reset: boolean) {
  const reason = err instanceof ApiError ? err.details?.reason : null
  switch (reason) {
    case 'username': return '请换一个账号。可用 3 至 32 位小写字母或数字，中间可加短横线。'
    case 'display_name': return '请检查姓名，或留空使用账号。'
    case 'password': return '密码需为 5 至 128 个字符，首尾不能有空格。'
    case 'taken': return '这个账号已存在，请换一个账号或在成员列表中查看。'
    case 'changed': return '账号或权限已有变动，请刷新成员列表后再确认。'
    case 'profile':
    case 'disabled': return '可选配置已改变，请关闭窗口并刷新。'
    default: return reset ? '暂时无法确认重置结果，请核对账号后重试。' : '暂时无法确认创建结果。可在这里重试，或刷新成员列表查看进度。'
  }
}

export function MemberDialog({target, profiles, close, complete, refresh}: Props) {
  const { api } = usePortal()
  const reset = !!target && target.stage !== 'incomplete'
  const [requestId] = useState(()=>target?.request_id ?? crypto.randomUUID())
  const [username, setUsername] = useState(target?.username ?? '')
  const [name, setName] = useState(target?.display_name ?? '')
  const [role, setRole] = useState<MemberRole>(target?.role ?? 'student')
  const [plan, setPlan] = useState<MemberProfile>(target?.profile ?? profiles[0]?.key ?? 'none')
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submitting = useRef(false)
  const account = useRef<HTMLInputElement>(null)
  const password = useRef<HTMLInputElement>(null)
  const profile = role === 'teacher' ? 'none' : plan
  const chosen = profiles.find(p=>p.key === profile)
  const title = reset ? '重置密码' : target ? '继续创建账号' : '新建账号'
  const submitLabel = reset ? '确认重置' : target ? '继续创建' : '创建账号'

  useEffect(() => {
    const frame = requestAnimationFrame(()=>(account.current ?? password.current)?.focus())
    return () => cancelAnimationFrame(frame)
  }, [])

  function dismiss() {
    if (submitting.current) return
    if (password.current) password.current.value = ''
    close()
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting.current || !password.current) return
    const value = password.current.value
    if (value.trim() !== value || [...value].length < 5 || [...value].length > 128) {
      setError('密码需为 5 至 128 个字符，首尾不能有空格。')
      password.current.focus()
      return
    }
    const draft = {
      username: username.trim(), display_name: name.trim(), role, profile, request_id: requestId,
    }
    submitting.current = true
    setBusy(true)
    setVisible(false)
    setError('')
    try {
      let message: string
      if (reset) {
        if (!api.adminResetMember) throw new Error()
        await api.adminResetMember(target, value)
        message = `已重置 ${draft.username} 的密码，下次登录时需本人修改。`
      } else {
        if (!api.adminCreateMember) throw new Error()
        const member = await api.adminCreateMember(draft, value)
        message = member.replayed ? draft.username+' 已创建，本次未更改密码。'
          : `已创建${roles[role]}账号 ${draft.username}。` + (profile === 'none' ? '' : `首次登录门户后开通${plans[profile]}。`)
      }
      if (password.current) password.current.value = ''
      complete(message)
    } catch (err) {
      setError(errorMessage(err, reset))
      refresh()
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  return <Modal title={title} onClose={dismiss} footer={<>
    <button className="btn btn-ghost" type="button" onClick={dismiss} disabled={busy}>取消</button>
    <button className="btn btn-primary" form="member-action" type="submit" disabled={busy}>
      {busy ? '正在提交…' : submitLabel}
    </button>
  </>}>
    <form className="member-form" id="member-action" autoComplete="off" onSubmit={submit}>
      {target ? <div className="member-target">
        <strong>{username}</strong>
        <span>{[name, roles[role], !reset && role==='student' && plans[profile]].filter(Boolean).join(' · ')}</span>
      </div> : <>
        <fieldset className="member-roles" aria-label="身份" disabled={busy}>
          {(['student','teacher'] as const).map(key => {
            const Icon = key === 'student' ? GraduationCap : BookOpen
            return <label key={key}>
              <input type="radio" name="role" value={key} checked={role === key} onChange={()=>setRole(key)}/>
              <span><Icon size={18} aria-hidden="true"/>{roles[key]}</span>
            </label>
          })}
        </fieldset>
        <Field label="账号">
          <input ref={account} autoComplete="off" autoCapitalize="none" spellCheck={false}
            value={username} onChange={e=>setUsername(e.target.value.toLowerCase())} required disabled={busy}
            maxLength={32} placeholder="学号或用户名，3 至 32 位"/>
        </Field>
      </>}
      <div className="member-password">
        <label className="field-label" htmlFor="initial-password">{reset ? '新密码' : '初始密码'}</label>
        <div>
          <input id="initial-password" ref={password} type={visible ? 'text' : 'password'} required
            disabled={busy} placeholder="至少 5 个字符" autoComplete="new-password" spellCheck={false}
            aria-describedby="member-credential-note" />
          <button type="button" className="icon-button" aria-label={visible ? '隐藏密码' : '显示密码'}
            disabled={busy} onClick={()=>setVisible(v=>!v)}>
            {visible ? <EyeOff size={18}/> : <Eye size={18}/>}
          </button>
        </div>
        <small id="member-credential-note">{reset ? '下次登录时需本人修改密码。' : '首次登录时需本人修改密码。'}</small>
      </div>
      {!target && <details className="member-options">
        <summary>
          <span>{role === 'teacher' ? '姓名' : '姓名与计算额度'}</span>
          <span>{[name.trim(), role === 'student' && plans[plan]].filter(Boolean).join(' · ') || '选填'}</span>
          <ChevronRight aria-hidden="true" size={16}/>
        </summary>
        <Field label="姓名（选填）">
          <input disabled={busy} value={name} onChange={e=>setName(e.target.value)}
            placeholder="留空显示账号" autoComplete="off" maxLength={64}/>
        </Field>
        {role==='student' && <Field label="计算额度" hint={chosen
          ? `${chosen.cores} 核 CPU · ${chosen.memory_gib} GiB 内存 · ${chosen.home_gib} GiB 个人盘 · ${chosen.workspaces} 个工作区`
          : undefined}>
          <select value={plan} disabled={busy} onChange={e=>setPlan(e.target.value as MemberProfile)}>
            {profiles.map(p=><option key={p.key} value={p.key}>{plans[p.key]}</option>)}
            <option value="none">{plans.none}</option>
          </select>
        </Field>}
      </details>}
      {error && <Alert tone="danger">{error}</Alert>}
    </form>
  </Modal>
}
